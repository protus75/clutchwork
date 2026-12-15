"""Read-only health projection from journal events and committed invoices."""

import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from clutch.driver import unwrap_fence
from clutch.enginelog import BACKUPS, engine_log_path
from clutch.help import TOPICS, topic_text
from clutch.journal import EventType, run_seq, run_terminals
from clutch.stagetimes import concurrency_seconds, stage_intervals, union_seconds
from clutch.status import CLOSED
from clutch.tickets import KINDS

SURFACES = {"resolve", "requisition_review", "implement", "review", "diagnose", "rework", "retro"}


DUPLICATE_OWNER_PATTERN = re.compile(
    r"\b(?:duplicate|second|parallel|competing)\s+(?:owner|parser|registry|codec|factory|implementation)\b|\bduplicate[- ]owner\b|\bundeclared\s+(?:boundar(?:y|ies)|public|exported|api|symbol)\b|\bcanonical\s+owner\b",
    re.IGNORECASE,
)


def parse_split(value: str) -> datetime:
    try:
        result = datetime.fromisoformat(value)
        if result.tzinfo is None or result.utcoffset() is None:
            raise ValueError
        return result
    except ValueError:
        raise ValueError(f"bad split {value} -- use an ISO-8601 timestamp with timezone") from None


def project_split(events, *, now, split):
    if isinstance(split, str):
        split = parse_split(split)
    elif split.tzinfo is None or split.utcoffset() is None:
        raise ValueError(f"bad split {split} -- use an ISO-8601 timestamp with timezone")
    valid = [e for e in events if datetime.fromisoformat(e.ts) <= now]
    before = [e for e in valid if datetime.fromisoformat(e.ts) < split]
    after = [e for e in valid if datetime.fromisoformat(e.ts) >= split]

    def period(selected, all_events, end):
        settled = _latest_settled(selected, end)
        states = Counter(e.body["to"] for e in settled.values())
        failures = Counter(e.body.get("stage") for e in selected if e.type == EventType.STATE_TRANSITION and e.body.get("to") == "premise_failed")
        rework = Counter(e.body.get("action") for e in selected if e.type == EventType.SIGNAL and e.body.get("signal") == "rework_order")
        snags = sum(e.type == EventType.STATE_TRANSITION and e.ticket in settled and e.body.get("to") == "gate_failed" and e.body.get("stage") == "review" for e in all_events)
        attempts = Counter(e.ticket for e in all_events if e.type == EventType.STATE_TRANSITION and e.body.get("to") == "running")
        merged = [attempts[stem] for stem, e in settled.items() if e.body["to"] == "merged"]
        findings = 0
        for e in selected:
            parts = (e.key or "").split("/")
            if e.type != EventType.EFFECT_COMPLETION or len(parts) != 6 or parts[0] != "llm" or parts[3] != "review":
                continue
            try:
                reply = json.loads(unwrap_fence(e.body["result"]["text"]))
                if not isinstance(reply, dict) or reply.get("verdict") != "snag" or not isinstance(reply.get("findings"), list):
                    continue
                findings += sum(
                    isinstance(f, dict) and f.get("code") in {"scope", "acceptance"} and bool(DUPLICATE_OWNER_PATTERN.search(f"{f.get('message', '')} {f.get('paved_road', '')}"))
                    for f in reply["findings"]
                )
            except KeyError, TypeError, ValueError, AttributeError:
                continue
        return {
            "settled": {state: states[state] for state in ("merged", "already_satisfied", "rejected")},
            "premise_failed": {**{stage: failures[stage] for stage in ("implement", "requisition", "review")}, "total": sum(failures.values())},
            "rework": {action: rework[action] for action in ("update", "split", "escalate")},
            "review_snags_mean": round(snags / len(settled), 3) if settled else 0.0,
            "first_pass_yield": round(sum(n == 1 for n in merged) / len(merged), 3) if merged else None,
            "duplicate_owner_findings": findings,
        }

    return {"split": split.isoformat(), "before": period(before, before, split), "after": period(after, valid, now)}


def _latest_settled(events, now):
    latest = {}
    for event in events:
        if event.type == EventType.STATE_TRANSITION and event.ticket and event.body.get("to") in CLOSED and datetime.fromisoformat(event.ts) <= now:
            latest[event.ticket] = event
    return latest


def window_start(events, now, window):
    match = re.fullmatch(r"([1-9][0-9]*)([hdt])", window)
    if not match:
        raise ValueError(f"bad window {window} -- use <N>h, <N>d, or <N>t")
    number, unit = int(match[1]), match[2]
    if unit != "t":
        return now - timedelta(**{"hours" if unit == "h" else "days": number})
    latest = {stem: datetime.fromisoformat(event.ts) for stem, event in _latest_settled(events, now).items()}
    times = sorted(latest.values(), reverse=True)
    return times[number - 1] if len(times) >= number else datetime.fromisoformat(events[0].ts) if events else now


def _summary(values):
    values = sorted(values)

    def percentile(p):
        position = p * (len(values) - 1)
        lower = math.floor(position)
        upper = math.ceil(position)
        return round(values[lower] + (values[upper] - values[lower]) * (position - lower), 1)

    return {"n": len(values), "p50": percentile(0.5), "p90": percentile(0.9), "max": round(values[-1], 1)}


IDLE_GAP_MINUTES = 30


def _utilization(records, start, now):
    intervals = sorted((row for row in stage_intervals(records) if start <= row[3] <= row[4] <= now), key=lambda row: row[3])
    sessions = []
    for row in intervals:
        if not sessions or row[3] - sessions[-1][1] >= timedelta(minutes=IDLE_GAP_MINUTES):
            sessions.append([row[3], row[4]])
        else:
            sessions[-1][1] = max(sessions[-1][1], row[4])
    span = sum((end - begin).total_seconds() for begin, end in sessions)
    busy = union_seconds(intervals)
    concurrency = concurrency_seconds(intervals, "implement")
    implements = [row for row in intervals if row[0] == "implement"]
    checks = {"solo": [], "overlapped": []}
    for row in intervals:
        if row[0] == "check":
            overlap = any(row[3] < other[4] and other[3] < row[4] for other in implements)
            checks["overlapped" if overlap else "solo"].append((row[4] - row[3]).total_seconds() / 60)
    return {
        "sessions": len(sessions),
        "span_hours": span / 3600,
        "busy_hours": busy / 3600,
        "idle_hours": (span - busy) / 3600,
        "implement_concurrency_pct": {key: seconds * 100 / busy if busy else 0.0 for key, seconds in concurrency.items()},
        "union_hours": {surface: union_seconds([row for row in intervals if row[0] == surface]) / 3600 for surface in ("implement", "check", "merge")},
        "check_minutes": {key: _summary(values) if values else None for key, values in checks.items()},
    }


def project_stats(events, kinds, checks, *, now, window, stage_events=()):
    events = [e for e in events if datetime.fromisoformat(e.ts) <= now]
    start = window_start(events, now, window)

    def inside(event):
        return start <= datetime.fromisoformat(event.ts) <= now

    selected = [e for e in events if inside(e)]
    settled = _latest_settled(events, now)
    settled = {stem: e for stem, e in settled.items() if inside(e)}
    states = Counter(e.body["to"] for e in settled.values())
    durations, groups, attempts, intake = defaultdict(list), {}, {}, {}

    timings = defaultdict(lambda: defaultdict(float))

    def sample(name, begin, end, sequence=None):
        if begin is not None and inside(end):
            minutes = (datetime.fromisoformat(end.ts) - datetime.fromisoformat(begin.ts)).total_seconds() / 60
            durations[name].append(minutes)
            if sequence is not None:
                timings[end.ticket, sequence][name] += minutes

    for index, e in enumerate(events):
        if datetime.fromisoformat(e.ts) > now:
            continue
        stem, body = e.ticket, e.body
        if e.type == EventType.SIGNAL and body.get("signal") == "ticket_intake" and stem:
            intake.setdefault(stem, e)
        if e.type == EventType.STATE_TRANSITION and stem:
            state = body.get("to")
            if state == "running":
                attempts[stem] = {"start": e, "implement": None, "review": None, "checked": False, "sequence": run_seq(events[:index], stem)}
            else:
                attempt = attempts.pop(stem, None)
                if attempt:
                    sample("attempt", attempt["start"], e, attempt["sequence"])
                    if not attempt["checked"]:
                        sample("check", attempt["implement"], e, attempt["sequence"])
                    if state == "merged" or body.get("stage") == "merge":
                        sample("merge", attempt["review"], e)
                if state == "merged":
                    sample("lead_time", intake.get(stem), e)
        parts = (e.key or "").split("/")
        if len(parts) == 6 and parts[0] == "llm" and parts[3] in SURFACES:
            group = "/".join(parts[:-1])
            data = groups.setdefault(group, {"start": None, "end": None, "surface": parts[3]})
            if e.type == EventType.EFFECT_INTENT and data["start"] is None:
                data["start"] = e
            if e.type == EventType.EFFECT_COMPLETION:
                data["end"] = e
            attempt = attempts.get(stem)
            if attempt and e.type == EventType.EFFECT_COMPLETION and parts[3] in {"implement", "review"}:
                attempt[parts[3]] = e
            if attempt and e.type == EventType.EFFECT_INTENT and parts[3] == "review" and not attempt["checked"]:
                sample("check", attempt["implement"], e, attempt["sequence"])
                attempt["checked"] = True
    for data in groups.values():
        if data["end"]:
            sample(data["surface"], data["start"], data["end"])
    commands = defaultdict(list)
    for e in selected:
        if e.type == EventType.EFFECT_COMPLETION and re.fullmatch(r"ticket-plane/[^/]+/\d+/checks", e.key or "") and e.key in checks:
            for result in checks[e.key].verification:
                if result.seconds is not None:
                    commands[" ".join(result.argv)].append(result.seconds / 60)
    cycles = {}
    for kind in (*KINDS, "unknown", "all"):
        stems = [s for s in settled if kind == "all" or kinds.get(s, "unknown") == kind]
        if not stems and kind != "all":
            continue
        counts = [sum(e.type == EventType.STATE_TRANSITION and e.ticket == s and e.body.get("to") == "running" for e in events) for s in stems]
        snags = sum(e.type == EventType.STATE_TRANSITION and e.ticket in stems and e.body.get("to") == "gate_failed" and e.body.get("stage") == "review" for e in events)
        merged = [counts[i] for i, s in enumerate(stems) if settled[s].body["to"] == "merged"]
        cycles[kind] = {
            "tickets": len(stems),
            "attempts_mean": sum(counts) / len(stems) if stems else 0,
            "attempts_max": max(counts, default=0),
            "review_snags_mean": snags / len(stems) if stems else 0,
            "first_pass_yield": sum(n == 1 for n in merged) / len(merged) if merged else None,
        }
    terminals = [e for e in selected if e.type == EventType.STATE_TRANSITION and e.body.get("to") not in {"running", "merged"}]
    escalations = [e for e in selected if e.type == EventType.STATE_TRANSITION and e.body.get("to") != "running" and e.body.get("dispatch") == "escalate"]
    escalated = {e.ticket for e in events if e.type == EventType.STATE_TRANSITION and e.body.get("to") != "running" and e.body.get("dispatch") == "escalate" and datetime.fromisoformat(e.ts) <= now}
    signals = [e.body for e in selected if e.type == EventType.SIGNAL]

    def signal_counts(signal, field):
        return dict(Counter(b[field] for b in signals if b.get("signal") == signal and b.get(field) is not None))

    costs = [e for e in selected if e.type == EventType.EFFECT_COMPLETION and isinstance(e.body.get("cost"), dict)]
    providers = {}

    def provider_row(name):
        return providers.setdefault(name, {"calls": 0, "failures": 0, "input_tokens": 0, "output_tokens": 0})

    for b in signals:
        if b.get("signal") == "provider_call_outcome":
            row = provider_row(b["provider"])
            row["calls"] += 1
            row["failures"] += b.get("failure_class") is not None
    surfaces = {}
    for e in costs:
        cost = e.body["cost"]
        provider = cost.get("provider") or "unknown"
        row = provider_row(provider)
        parts = (e.key or "").split("/")
        surface_row = None
        if len(parts) == 6 and parts[0] == "llm":
            surface_row = surfaces.setdefault(parts[3], {}).setdefault(provider, {"input_tokens": 0, "output_tokens": 0})
        for direction in ("input_tokens", "output_tokens"):
            value = cost.get(direction) or 0
            row[direction] += value
            if surface_row is not None:
                surface_row[direction] += value
    for row in providers.values():
        row["output_tokens_per_merge"] = row["output_tokens"] / states["merged"] if states["merged"] else None
    merge_minutes = {"clean": [], "post_rebase_regate": []}
    for surface, _, _, begin, end, fields in stage_intervals(stage_events):
        if surface == "merge" and start <= begin <= end <= now and isinstance(fields.get("regate"), bool):
            merge_minutes["post_rebase_regate" if fields["regate"] else "clean"].append((end - begin).total_seconds() / 60)
    merge_split = {}
    for name, values in merge_minutes.items():
        summary = _summary(values) if values else {"n": 0, "p50": None, "p90": None}
        merge_split[name] = {"n": summary["n"], "total_hours": sum(values, 0.0) / 60, "p50": summary["p50"], "p90": summary["p90"]}
    latest = {}
    for event in selected:
        if event.type == EventType.EFFECT_COMPLETION and re.fullmatch(r"ticket-plane/[^/]+/\d+/checks", event.key or "") and event.key in checks:
            latest[event.ticket] = checks[event.key]
    implements = defaultdict(list)
    for surface, stem, attempt, begin, end, _ in stage_intervals(stage_events):
        if start <= begin <= end <= now:
            minutes = (end - begin).total_seconds() / 60
            if surface == "implement":
                implements[stem, attempt].append(minutes)
            elif surface == "merge":
                timings[stem, attempt]["merge"] += minutes
    buckets = {}
    counts = Counter(e.ticket for e in events if e.type == EventType.STATE_TRANSITION and e.body.get("to") == "running")
    for name, lower, upper in (("0-50", 0, 50), ("51-150", 51, 150), ("151-350", 151, 350), ("351-700", 351, 700), ("701+", 701, math.inf)):
        stems = {stem for stem, invoice in latest.items() if lower <= invoice.inserted_lines <= upper}
        merged = [counts[stem] for stem in stems if stem in settled and settled[stem].body["to"] == "merged"]
        ai = [minutes for (stem, _), values in implements.items() if stem in stems for minutes in values]
        gate = [values.get("check", 0) + values.get("merge", 0) for (stem, _), values in timings.items() if stem in stems and ("check" in values or "merge" in values)]
        attempt_minutes = sum(values.get("attempt", 0) for (stem, _), values in timings.items() if stem in stems)
        buckets[name] = {
            "tickets": len(stems),
            "first_pass_yield": round(sum(n == 1 for n in merged) / len(merged), 3) if merged else None,
            "attempts_mean": round(sum(counts[stem] for stem in stems) / len(stems), 3) if stems else None,
            "implement_minutes_p50": _summary(ai)["p50"] if ai else None,
            "check_merge_minutes_p50": _summary(gate)["p50"] if gate else None,
            "ai_share": sum(ai) / attempt_minutes if attempt_minutes else None,
        }
    verdicts = {}
    for event in events:
        if event.type == EventType.SIGNAL and event.body.get("signal") == "diagnosis":
            verdicts[event.ticket] = event.body.get("verdict")
    incomplete = {"by_verdict": dict.fromkeys(("split", "retry", "escalate", "none"), 0), "by_cause": dict.fromkeys(("fast_quit", "timeout_or_cap"), 0)}
    for stem in {e.ticket for e in selected if e.ticket}:
        for attempt, terminal in enumerate(run_terminals(events, stem)):
            if not (start <= datetime.fromisoformat(terminal.ts) <= now and terminal.body.get("to") == "incomplete" and terminal.body.get("stage") == "implement"):
                continue
            verdict = verdicts.get(stem)
            incomplete["by_verdict"][verdict if verdict in incomplete["by_verdict"] else "none"] += 1
            invoice = checks.get(f"ticket-plane/{stem}/{attempt}/checks")
            fast = invoice is not None and not invoice.changed_files and any(minutes < 1 for minutes in implements[stem, attempt])
            incomplete["by_cause"]["fast_quit" if fast else "timeout_or_cap"] += 1
    return {
        "window": {"spec": window, "start": start.isoformat(), "end": now.isoformat(), "events": len(selected)},
        "throughput": {
            "intake": sum(b.get("signal") == "ticket_intake" and b.get("new") is True for b in signals),
            "settled": {s: states[s] for s in ("merged", "already_satisfied", "rejected")},
            "merged_per_day": states["merged"] / max(1, (now - start).total_seconds() / 86400),
        },
        "durations": {name: _summary(values) for name, values in durations.items()},
        "verification": {name: _summary(values) for name, values in sorted(commands.items(), key=lambda item: (-len(item[1]), item[0]))[:10]},
        "cycles": cycles,
        "ladder": {
            "escalations": len(escalations),
            "stems": len({e.ticket for e in escalations}),
            "rungs": dict(Counter(f"{e.body['rung']['tier']}/{e.body['rung']['effort']}" for e in escalations if e.body.get("rung"))),
            "outcomes": dict(Counter(e.body["to"] for s, e in settled.items() if s in escalated)),
        },
        "failures": {
            "terminals": dict(Counter(f"{e.body.get('to')}@{e.body.get('stage') or '-'}" for e in terminals)),
            "reasons": [list(pair) for pair in Counter(e.body["reason"][:80] for e in terminals if e.body.get("reason")).most_common(10)],
            "dispatch": dict(Counter(e.body["dispatch"] for e in terminals if e.body.get("dispatch"))),
            "diagnosis": signal_counts("diagnosis", "verdict"),
            "rework": signal_counts("rework_order", "action"),
            "requisition": signal_counts("requisition_verdict", "verdict"),
        },
        "holds": {
            "reject_queue_arrivals": sum(e.body.get("routed") == "reject_queue" for e in terminals),
            "keeps": dict(Counter(b["actor"] for b in signals if b.get("signal") == "reject_verdict" and b.get("verdict") == "keep" and b.get("actor"))),
            "abandoned": sum(e.body.get("to") == "abandoned" for e in terminals),
            "droughts": sum(e.body.get("reason") == "provider_drought" for e in terminals),
        },
        "usage": {"by_provider": providers, "by_surface": surfaces},
        "utilization": _utilization(stage_events, start, now),
        "merge_split": merge_split,
        "sizing": {"buckets": buckets, "incomplete_implement": incomplete},
    }


def render_stats(stats):
    return "\n\n".join(f"{key}:\n{json.dumps(value, indent=2)}" for key, value in stats.items()) + "\n"


def stats_tree(stats):
    """Turn a stats projection into generic display rows."""

    def display(value):
        return "–" if value is None else str(value)

    def row(key, value):
        if isinstance(value, dict):
            if all(not isinstance(v, (dict, list)) for v in value.values()):
                return {"label": key, "description": " · ".join(f"{k} {display(v)}" for k, v in value.items()), "children": []}
            children = [row(k, v) for k, v in value.items()]
        elif isinstance(value, list):
            children = [{"label": display(label), "description": display(count), "children": []} for label, count in value]
        else:
            return {"label": key, "description": display(value), "children": []}
        return {"label": key, "description": "", "children": children}

    rows = []
    for key, value in stats.items():
        label = f"{key} {value['spec']} · {value['start']}" if key == "window" else key
        if isinstance(value, dict):
            children = [row(k, v) for k, v in value.items()]
        elif isinstance(value, list):
            children = row(key, value)["children"]
        else:
            children = [row(key, value)]
        item = {"label": label, "description": "", "children": children}
        if f"stat.{key}" in TOPICS:
            item["tooltip"] = topic_text(f"stat.{key}")
        rows.append(item)
    return rows


async def collect_stats(checkout, events, now, window):
    from clutch.stages import Invoice
    from clutch.tickets import CHECKS_FILE, artifact_path, read_tolerant, ticket_path

    start = window_start(events, now, window)
    kinds = {}
    for stem in {e.ticket for e in events if e.ticket}:
        try:
            kind = read_tolerant((checkout.repo / ticket_path(stem)).read_text()).frontmatter.get("kind")
            if kind in KINDS:
                kinds[stem] = kind
        except OSError, UnicodeError:
            pass
    checks = {}
    for e in events:
        if e.type == EventType.EFFECT_COMPLETION and e.ticket and re.fullmatch(r"ticket-plane/[^/]+/\d+/checks", e.key or "") and start <= datetime.fromisoformat(e.ts) <= now:
            text = await checkout.git._run(checkout.repo, "show", f"{e.body['result']['commit']}:{artifact_path(e.ticket, CHECKS_FILE)}")
            checks[e.key] = Invoice.model_validate_json(text)
    log = engine_log_path(checkout.config.state_dir)
    stage_events = []
    for index in range(BACKUPS, -1, -1):
        path = log.with_name(f"{log.name}.{index}") if index else log
        try:
            lines = checkout.fs.read_bytes(path).decode(errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                stage_events.append(json.loads(line))
            except ValueError:
                continue
    return project_stats(events, kinds, checks, now=now, window=window, stage_events=stage_events)
