<!-- clutch:meta
schema: clutch.meta/1.0
kind: plan
purpose: Synthesized scope review of the evidence-trail plan. Verdict: TRIMMABLE, with no stated metric. It defers JSON Schema generation and the `clutch evidence schema` verb, cuts the ./dev.py twins and records a minimal plan.
relates: [docs/evidence-trail/plan.md, docs/evidence-trail/reviews/buildability.md]
owner: engine
verified: ce8ee3a5
hash: 74653b35d52e7a06cb0c09a56d2fab1ce47b8a3e16cc8a261e06f083ac531ec4
-->
# scope review of plan.md

Verdict: TRIMMABLE

Metric status: NO-METRIC. All three reviewers agree that the plan states goals (L12-L14) and principles (L24-L31) but no quantity to minimize or maximize. Principle 2 (L27) is a rule for choosing what to record. evidence.max_gb (L31, L86) is a limit, not an objective. That leaves no metric to rank or sequence features against, so this synthesis checks only whether each feature traces to a stated goal. One multi-reviewer cluster about an untraceable feature survives verification. JSON Schema generation and the `clutch evidence schema` verb (L191) were flagged by 2 of 3 reviewers. When I re-ran the steelman search, the only justification was L191 itself: 'tools outside clutch can validate records without importing clutch'. The plan names no such tool. Every reader it names (export, eval, renormalize, L186) runs inside clutch and uses the pydantic models. Deferring this feature keeps every stated goal intact, so the scope is TRIMMABLE, not GOLD-PLATED. No 3/3 untraceable cluster exists. Two of the reviewers' own keep-findings belong in the findability list. The reason for `native_ids` is Open decision 1 (L258), not the over-record table (L206). The reason for the coverage report is ticket 8's gate (L243) and the normalizer-drift risk (L251), not L189-L190. Three single-reviewer findings form the low-confidence tail: the `./dev.py` second command surface (L227), ticket 7's scope, which contradicts L82 ('untouched by this plan'), and the `visibility: summary` value (L163). The `env_names` finding was dropped as opinion. MINIMAL PLAN (every row has already merged per L18, so this serves as the record and as a guard against re-accretion): (1) evidence-store: blob store, schema module, strict writer, tolerant reader, max_gb and prune, with JSON Schema generation deferred. (2) evidence-envelope: start.json/end.json, arrival times, rusage, tree ids, CLI version, call_key, and deletion of spools/providers/; this is the P0 cause fix. (3) and (4) the Codex and Claude normalizers with their fixtures; they can run in parallel, and the Codex fixture pins the input_tokens basis. (5) evidence-verbs limited to show, renormalize and coverage; coverage is kept because ticket 8 is gated on it, and schema is deferred. (6) one-parser-per-provider after a release of real traffic and a coverage report. The Gemini normalizer follows gemini-provider. Outside the core: ticket 7 (spools-onto-evidence-store) carries its low-confidence disposition, either defer it to docs/training-data/plan.md or fix the L82 contradiction. The `./dev.py` subcommands are cut.

## cut

Agreement: models

| Provider | Model | Verdict |
| --- | --- | --- |
| claude | claude-opus-5-5 | - |
| codex | gpt-6.3-astra | NO-METRIC |
| codex | gpt-6.2-sol | NO-METRIC |

## synthesis

| Provider | Model | Verdict |
| --- | --- | --- |
| claude | claude-opus-5-5 | TRIMMABLE |

## Ranked clusters

- [3] **Blocking** L24-L31 — 3/3 convergence, blocking. The title paragraph, Roadmap and Principles (L10-L31) state goals and constraints. The constraints are 'cheap to record and impossible to rebuild' (L27) and 'Always on, bounded' (L31, with a 20 GB default at L86). None of them is a quantity the plan optimizes. The risks (L247-L252) weigh disk use, temporary-index cost and drift one at a time and never order them against each other. Steelman (m0): this is a data-capture layer whose real objective is completeness ('any field a later schema version needs can be recovered', L12). Verified: no metric appears anywhere in the document. Loss if a metric is added: one sentence. Without one, inversion and cost-versus-contribution ranking of tickets 1-8 (L234-L243) cannot be done. — Shrink: add one sentence to Principles naming the metric. Example: 'minimize live-only facts lost per call, subject to evidence.max_gb'. Until then, scope review is limited to traceability, and the disk cap is treated as a constraint.
- [2] L191 — 2/3 convergence (m0, m2), untraceable. JSON Schema generation (bundled into ticket 1, L236) and the `clutch evidence schema` verb (ticket 6, L241; the verbs row, L227) rest only on 'tools outside clutch can validate records without importing clutch' (L191). Verified by re-running the steelman search: the document names no outside tool, host or consumer. Every named reader (export, eval, renormalize, L186) runs inside clutch, and no other section depends on the generated schema. Loss: an outside consumer would have to import clutch or hand-write a schema. The goals survive because the strict writer (L186) already validates every record. Opinion (m0): generation is cheap with pydantic, so the real cost is a verb plus its help, docs and tests. — Defer: remove 'JSON Schema generation' from ticket 1 (L236), remove `schema` from ticket 6 (L241) and the verbs row (L227), and add a line under Versioning saying JSON Schema export waits for a named outside consumer.

## Findability

- [1] L206 — `native_ids` looks speculative where it is listed: the over-record table justifies it with 'if a host ever needs them' (L206). The real justification is Open decision 1 (L258), which refuses to copy provider session logs because '`native_ids` keeps the join possible later'. Principle 2 (L27) also covers it, since the ids are live-only and cheap. The justification exists, but it sits where a reader of the table would not look. — Keep the field. Reword the reason at L206 to cite Open decision 1 instead of 'if a host ever needs them'.
- [1] L189-L190 — `clutch evidence coverage` and the per-version `unverified` flag (L189-L190) look like extra tooling at their definition. They carry load elsewhere: ticket 8 is gated on 'a coverage report that maps nearly every event' (L243), and the normalizer-drift risk depends on them ('The coverage report and per-version fixtures make drift visible', L251). Cutting them would break ticket 8's gate. The justification exists but is not cited where the feature is defined. — Keep as written. Optionally add to L190 that the report is the gate for ticket 8 (L243) and the drift control (L251).

## Low confidence

- [1] L227 — Single reviewer (m0). The Where-each-piece-lives row puts the evidence verbs in `clutch/__main__.py` 'plus `./dev.py` subcommands' (L227), a second entry point for the same four verbs. Ticket 6 (L241) lists only the verbs, and no goal needs a second surface. Steelman search: the phrase appears only once and nothing in the document defends it. Loss if cut: none, because operators run the same verbs through `clutch`. — Cut: delete 'plus `./dev.py` subcommands' from L227.
- [1] L242 — Single reviewer (m0). Ticket 7 (L242) moves the per-attempt `spools/<stem>/<attempt>/` (prompt, output, check output) into the store and deletes `spools/`. Check output and per-attempt output are not model calls (the goal at L12), and Record layout says that directory 'is untouched by this plan' (L82). That internal contradiction is a fact. The reviewer's suggestion that the ticket belongs in the training-data plan is opinion. Steelman: 'One capture path' (L242) echoes the no-dual-path argument (L82), attempt manifests already live in the store (L79), and the ticket was decided on 2026-11-14 (L242). Loss if deferred: two directories remain. The model-call goals survive either way. — Either defer ticket 7 to docs/training-data/plan.md and keep L82 as this plan's scope line, or keep the ticket and rewrite L82 so it no longer says the spools are untouched.
- [1] L163 — Single reviewer (m0). The reasoning `visibility` field (L163) has four values. `text` and `count_only` restate which of `text_blob` or `tokens` is set (L152-L153). `summary` maps to no provider in the document: Claude exposes text, Codex a count, and the others are unknown (L45). Steelman: Open decision 2 (L259) uses `visibility: text` so the export can exclude thinking per run. Loss if shrunk: a future summary-only provider would need a minor schema bump, which L185 allows. — Shrink: drop `summary` from the closed list at L163 until a normalizer fixture shows one, then add it in a minor bump (L185).

## Dropped findings

- m1:scope-02 — Single-reviewer finding whose disposition rests on its labeled OPINION ('insufficiently justified'). The steelman search finds load: Principle 2 (L27) covers live-only facts like the process environment, and L136 limits capture to names, which cost almost nothing. No other reviewer flagged `env_names` (L103-L104).

## Disagreements

- Verdicts differed. m1 and m2 returned NO-METRIC. m0 returned no verdict but led with NO-METRIC and went on to report traceability findings.
- The NO-METRIC remedy differs. m0 wants a metric sentence added to Principles so later reviews can rank tickets. m1 and m2 instead limit review to traceability and treat the disk cap as a constraint. This is a choice for the owner, not something to average.
- `env_names` (L103-L104): m1 would remove it as gold-plating. m0 and m2 reviewed the envelope and did not flag it, which implicitly accepts Principle 2 (L27) as its justification.
- Ticket 7 (L242): only m0 says it exceeds this plan's scope. m1 and m2 accepted the ticket breakdown. The L82 versus L242 contradiction stands either way.
- JSON Schema (L191): m0 and m2 would defer it. m1 raised no finding, which implies it accepts the extension principle in the title paragraph (L12) as enough.
