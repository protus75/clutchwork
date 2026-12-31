"""The CLI module entry: `uv run python -m clutch <verb>`.

The composition root: the only place real seams are constructed. Exit 2 is an engine-plane refusal.
"""

import argparse
import asyncio
import getpass
import json
import os
import re
import signal
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence, Set
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

import duckdb

import clutch
from clutch import antigravity, ask, context, control, drain, index, issue, observe, requisition, runner, seams, serve, tickets, triage
from clutch.backup import BackupError
from clutch.box import BOX_DIR, Box, UnknownBoxId
from clutch.config import Backup, ConfigError, ConfigSnapshot, load_config, load_config_text, migrate_config
from clutch.daemon import DaemonCore, PauseConsumer, StartupBoundary, daemon_core
from clutch.git import Git, GitError
from clutch.journal import EventType, Journal, JournalCorruption, last_transition
from clutch.llm import TIERS, LLMRequest
from clutch.lockfile import Lockfile, LockHeld
from clutch.notify import NOTIFY_TIMEOUT_S, NotificationReconciler
from clutch.providers import (
    ADAPTERS,
    INSTALL_TIMEOUT_S,
    PLACEHOLDER,
    PREFLIGHT_TIMEOUT_S,
    PROBE_PROMPT,
    ProviderLLM,
    ProviderSession,
    ProviderSetupError,
    child_env,
    cli_status,
    suggest_config,
    tool_env,
)
from clutch.rclone import Rclone, RcloneError
from clutch.redact import Redactor
from clutch.restart import Restart
from clutch.seams import Clock, CommandNotifications, ExecutableNotFound, LocalFileSystem, ProcessExec, SubprocessExec
from clutch.service import ServiceClient, ServiceError, ServiceUnavailable, StateService, default_socket_path, upgrade_self
from clutch.statedb import default_data_dir, default_db_path
from clutch.status import admission_facts, latest_transitions, lint_admission, order_admission, overdue, project, reject_queue, render, review_admission
from clutch.storm import StormLedger
from clutch.tickets import (
    KINDS,
    PRIORITIES,
    Ticket,
    TicketInvalid,
    _load_frontmatter,
    evidence_findings,
    lint_findings,
    missing_evidence_findings,
    order,
    split_frontmatter,
    stem_findings,
    template,
    ticket_path,
    validate_ticket,
)
from clutch.timers import Timers
from clutch.workspace import ProjectEntry, WorkspaceError, default_workspace_dir, detect_check_profile, upsert_workspace_project

GIT_TIMEOUT_S = 30.0

INDEX_FINDING_EXITS = {"db_open_failed": 2, "git_failed": 1, "embed_failed": 1, "call_unreadable": 1, "box_unreadable": 1, "vss unavailable": 1, "fts unavailable": 1}


def _config_reloader(path, repo):
    return lambda: load_config(path, cwd=repo)


def _observe_context(repo, config, config_path, exec_, git, env):
    return observe.Context(repo.resolve(), config.state_dir.resolve(), (config_path or repo / "config.yaml").resolve(), exec_, git, child_env(env, config))


async def _service_command(client, args, subverb, env):
    if subverb == "ping":
        return await client.ping(ensure_started=args.start)
    if subverb == "stop":
        return await client.call("shutdown", ensure_started=False)
    if subverb == "status":
        from clutch.mcp import service_status

        return await service_status(client, args.project, args.active_only)
    if subverb == "add":
        root = args.root_path.resolve()
        directory = args.workspace or default_workspace_dir(env)
        if directory and directory.resolve().is_relative_to(root):
            raise WorkspaceError("Choose a workspace outside the project")
        params = {"slug": args.slug or root.name, "root_path": str(root), "default_branch": args.branch, "active": True}
        if profile := detect_check_profile(root):
            params["check_profile"] = profile
        result = await client.call("project.register", params)
        if directory:
            upsert_workspace_project(directory, ProjectEntry(**params))
        return result
    return await client.call("project.list", {"active_only": args.active_only})


def _fail(verb, message):
    print(f"clutch {verb}: {message}", file=sys.stderr)
    return runner.EXIT_REFUSED


def _locked(state_dir, verb, *, instance_id=None, clock):
    return runner._locked(state_dir, verb, instance_id=instance_id, clock=clock, lock_factory=Lockfile)


def _clock() -> datetime:
    return datetime.now(UTC)


async def _preflighted_llm(checkout: runner.Checkout, session: ProviderSession) -> ProviderLLM:
    llm = ProviderLLM(checkout.config, exec_=checkout.exec_, fs=checkout.fs, env=checkout.env, cwd=checkout.repo, timeout=runner.call_timeout(checkout.config), session=session)
    session.timers.reconstruct()
    session.timers.fire_due()
    problems = await session.preflight_once(checkout.config, llm, llm.preflight) if session.active else []
    if problems:
        raise ProviderSetupError("; ".join(problems))
    return llm


def build_control(checkout: runner.Checkout) -> PauseConsumer:
    """Compose without reading requests, publishing discovery, or starting tasks."""
    from clutch.daemon import storm_producer_for_config

    box = storm_producer_for_config(checkout.config, fs=checkout.fs, journal=checkout.journal, clock=checkout.clock)
    consumer = PauseConsumer(
        journal=checkout.journal,
        lifecycle_id=uuid4().hex,
        state_dir=checkout.config.state_dir,
        fs=checkout.fs,
        sleep=checkout.sleep,
        files=lambda: (checkout.config.state_dir / "control/inbox").glob("*"),
        read=Path.read_bytes,
        known=lambda stem: (checkout.repo / ticket_path(stem)).is_file() or any(e.ticket == stem for e in checkout.journal.read()),
        recover=box.recover,
        storm_holds=StormLedger(journal=checkout.journal, clock=checkout.clock).holds,
    )
    timers = Timers(journal=checkout.journal, clock=checkout.clock, sleep=checkout.sleep)
    consumer.providers = ProviderSession(checkout.config, journal=checkout.journal, clock=checkout.clock, sleep=checkout.sleep, timers=timers)
    consumer.load_config = _config_reloader(None, checkout.repo)
    return consumer


def _admission_max_runs(parallel):
    return parallel.max_runs if parallel.enabled else 1


def build_daemon_core(
    checkout: runner.Checkout,
    *,
    config_path: Path | None = None,
    read: Callable[[str], str | None],
    debounce: float,
    quarantined: Callable[[], Set[str]],
    drought_parked: Callable[[], Set[str]],
    completed_unmerged: Callable[[], int],
    prepare: Callable[[runner.Checkout], Awaitable[runner.Dispatch]] = runner.prepare_pipeline,
    log: Callable[..., None] | None = None,
) -> DaemonCore:
    """Compose the production core without starting consumers or preparing a dispatch."""
    consumer = checkout.control or build_control(checkout)
    consumer.load_config = _config_reloader(config_path, checkout.repo)
    checkout = replace(checkout, control=consumer)

    def bind(snapshot: ConfigSnapshot) -> runner.Dispatch:
        local = replace(checkout, config=snapshot)

        async def dispatch(ticket: Ticket) -> str:
            callback = await prepare(local)
            tier, _ = runner.capability(ticket, checkout.journal.read())
            drought = consumer.providers.drought(snapshot, tier, "implement") if consumer.providers.active else None
            if drought:
                consumer.providers.park(ticket.stem, drought)
                core.scheduler.update(ticket)
                return "infra_error"
            result = await callback(ticket)
            history = checkout.journal.read()
            body = last_transition(history, ticket.stem) or {}
            if "provider_drought" in body:
                core.scheduler.update(ticket)
            return result

        return dispatch

    core = daemon_core(
        checkout.repo,
        journal=checkout.journal,
        state_dir=checkout.config.state_dir,
        fs=checkout.fs,
        load=_config_reloader(config_path, checkout.repo),
        bind=bind,
        read=read,
        ticket_sha=lambda stem: checkout.git.rev_parse(checkout.repo, f"HEAD:{ticket_path(stem)}"),
        clock=checkout.clock,
        sleep=checkout.sleep,
        debounce=debounce,
        quarantined=quarantined,
        drought_parked=drought_parked,
        completed_unmerged=completed_unmerged,
        max_unmerged=checkout.config.scheduler.max_unmerged,
        max_runs=_admission_max_runs(checkout.config.scheduler.parallel),
        before_dispatch=consumer.checkpoint,
        control=consumer,
        log=log,
    )
    timers = consumer.providers.timers
    restart = Restart(checkout, timers=timers, owned=lambda: core.admission.occupied())
    core.admission.restart = restart
    core.admission._before_dispatch = StartupBoundary(restart, consumer).checkpoint

    def provider_holds():
        held = set(drought_parked())
        for stem, event in latest_transitions(checkout.journal.read()).items():
            if route := event.body.get("provider_drought"):
                snapshot = load_config(config_path, cwd=checkout.repo)
                if consumer.providers.drought(snapshot, route["tier"], route["surface"]):
                    held.add(stem)
        return held

    core.scheduler.flake_fixes = lambda: drain.flake_fixes(Box(checkout.config.state_dir / BOX_DIR, checkout.fs).messages())
    core.scheduler.drought_parked = provider_holds
    return core


def build_serve(
    checkout: runner.Checkout, *, config_path=None, read=None, stems=None, prepare=runner.prepare_pipeline, signals=None, failure=None, argv=("engine", "serve"), reexec=None
) -> serve.Serve:
    """Compose filesystem delivery at the same root as every other real seam."""

    def read_ticket(stem):
        path = checkout.repo / ticket_path(stem)
        return path.read_text() if path.is_file() else None

    return serve.Serve(
        checkout,
        config_path=config_path,
        read=read or read_ticket,
        stems=stems or (lambda: (p.parent.name for p in (checkout.repo / "tickets").glob("*/ticket.md"))),
        prepare=prepare,
        signals=signals,
        failure=failure,
        argv=argv,
        reexec=reexec,
    )


def build_notifications(checkout: runner.Checkout, *, config_path: Path | None, log) -> NotificationReconciler:
    executor = SubprocessExec()  # Never alias active work or the self-upgrade handoff.

    def compose(config):
        return CommandNotifications(executor, cwd=checkout.repo, env=child_env(checkout.env, config, serving=None), timeout=NOTIFY_TIMEOUT_S, scrub=Redactor.from_config(config, checkout.env).scrub)

    return NotificationReconciler(
        journal=checkout.journal, clock=checkout.clock, config_path=config_path or checkout.repo / "config.yaml", load=_config_reloader(config_path, checkout.repo), compose=compose, log=log
    )


def watchdog_observation(workspace: Path, fence):
    from clutch.watchdog import ScopeObservation

    def snapshot():
        files = {}
        for prefix in fence:
            path = workspace / prefix
            paths = path.rglob("*") if path.is_dir() else (path,)
            for candidate in paths:
                if candidate.is_file():
                    files[candidate.relative_to(workspace).as_posix()] = candidate.read_bytes()
        return files

    return ScopeObservation(fence, snapshot)


def watchdog_notifications(config, env, effects, log, *, redactor, cwd, **context):
    from clutch.notify import WatchdogNotifications

    return WatchdogNotifications(
        effects=effects,
        notifications=CommandNotifications(SubprocessExec(), cwd=cwd, env=child_env(env, config, serving=None), timeout=NOTIFY_TIMEOUT_S, scrub=redactor.scrub),
        argv=config.notify,
        log=log,
        **context,
    )


def _command(subparsers, name, *, summary, does, reads, writes, lock, exits, examples):
    return subparsers.add_parser(
        name,
        help=summary,
        description=f"{does}\n\nReads: {reads}\nWrites: {writes}\nLock: {lock}\nExit codes: {exits}",
        epilog="Examples:\n" + "\n".join(f"{example}\n  {does}" for example in examples),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )


def _subparsers(parser):
    return next((a for a in parser._actions if isinstance(a, argparse._SubParsersAction)), None)


def _history_limit(value):
    if value == "all":
        return value
    if not value.isascii() or not value.isdigit():
        raise argparse.ArgumentTypeError("expected a non-negative integer or all")
    return int(value)


def _limit_value(value, default):
    return default if value is None else None if value == "all" else value


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="clutch", usage="%(prog)s [-h] [--config CONFIG] <command> ...", description="Host guides: clutch host docs")
    ap.add_argument("--config", type=Path, help="config path (default: config.yaml at the checkout root)")
    sub = ap.add_subparsers(dest="verb", required=True, metavar="<command>")
    doc = sub.add_parser(
        "doc",
        help="inspect, draft, derive and render documents",
        description="Inspect document instructions and sets, draft, derive, revise or render Markdown. Subcommands: facets, draft, derive, fold, apply, render, status.",
        epilog="Examples:\nclutch doc facets\nclutch doc draft --from notes.md --out docs/design\nclutch doc derive docs/design --type spec --audience developer\nclutch doc fold docs/design/spec.md\nclutch doc apply docs/design/reviews/scope.md\nclutch doc render docs/plan.md\nclutch doc status",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    doc_sub = doc.add_subparsers(dest="doc_verb", required=True)
    draft = _command(
        doc_sub,
        "draft",
        summary="Draft a canonical Markdown document",
        does="Draft from files, globs or indexed topics and check required headings and open decisions.",
        reads="Host configuration, source files, optional project index and tone examples.",
        writes="Canonical Markdown, docset.yaml and model call records.",
        lock="None.",
        exits="0 on success, 2 for invalid inputs, existing targets or model failure.",
        examples=["clutch doc draft --from notes.md --out docs/design", 'clutch doc draft --from "merge queue" --out docs/queue --json'],
    )
    draft.add_argument("--out", required=True, type=Path, help="Document set directory")
    draft.add_argument("--from", dest="sources", required=True, nargs="+", help="Source files, globs or indexed topics")
    draft.add_argument("--type", default="plan", help="Document type (default plan)")
    draft.add_argument("--audience", default="developer", help="Audience (default developer)")
    draft.add_argument("--tone", default="default", help="Tone facet (default or examples)")
    draft.add_argument("--examples", nargs="*", type=Path, default=(), help="Tone sample files")
    draft.add_argument("--canonical", help="Canonical filename (default TYPE.md)")
    draft.add_argument("--overwrite", action="store_true", help="Replace existing canonical Markdown and manifest")
    draft.add_argument("--json", action="store_true", help="Print the full draft result")
    derive = _command(
        doc_sub,
        "derive",
        summary="Derive Markdown and audit fidelity",
        does="Adapt a canonical document to a target type, audience and tone and audit the result. Use --stale to rebuild stale files with their recorded facets.",
        reads="Host configuration, docset.yaml, canonical Markdown, target status and optional tone examples.",
        writes="Derived Markdown, a dated fidelity report, docset.yaml and model call records.",
        lock="None.",
        exits="0 for an audited draft, 2 for invalid inputs, local edits or model failure.",
        examples=[
            "clutch doc derive docs/design --stale",
            "clutch doc derive docs/design --type spec --audience developer",
            "clutch doc derive docs/design/docset.yaml --type overview --audience user --json",
        ],
    )
    derive.add_argument("docset", type=Path, help="Document directory or docset.yaml")
    derive.add_argument("--type", help="Target document type")
    derive.add_argument("--audience", help="Target audience")
    derive.add_argument("--tone", default="default", help="Tone facet (default or examples)")
    derive.add_argument("--out", help="Output path relative to the document set")
    derive.add_argument("--examples", nargs="*", type=Path, default=(), help="Tone sample files")
    derive.add_argument("--discard-edits", action="store_true", help="Overwrite local changes in the derived document")
    derive.add_argument("--json", action="store_true", help="Print the full derivation result")
    derive.add_argument("--stale", action="store_true", help="Rebuild stale documents without --type, --audience or --out")
    fold = _command(
        doc_sub,
        "fold",
        summary="Propose canonical edits from a diverged document",
        does="Separate changes in meaning and style for owner review.",
        reads="Host configuration, docset.yaml, canonical and edited Markdown and optional base snapshot.",
        writes="A patch and proposal under reviews/ and model call records. Canonical text stays unchanged.",
        lock="None.",
        exits="0 for a proposal, 2 on refusal or model failure.",
        examples=["clutch doc fold docs/design/spec.md", "clutch doc fold docs/design/spec.md --base prior.md --json"],
    )
    fold.add_argument("path", type=Path, help="Diverged derived document")
    fold.add_argument("--base", type=Path, help="Earlier derived snapshot to compare")
    fold.add_argument("--json", action="store_true", help="Print proposal details")
    apply = _command(
        doc_sub,
        "apply",
        summary="Propose review edits or decide a proposal",
        does="Propose a canonical patch from a report or accept or reject an existing proposal.",
        reads="Canonical Markdown, docset.yaml and a report with host configuration, or a proposal and patch without configuration.",
        writes="Proposal files under reviews/ and model call records. Decisions remove proposal files. Acceptance updates canonical text and section hashes.",
        lock="None.",
        exits="0 on success, 2 on refusal or model failure.",
        examples=[
            "clutch doc apply scope.md --docset docs/design",
            "clutch doc apply reviews/edit.proposal.json --accept --patch edited.patch",
            "clutch doc apply reviews/edit.proposal.json --reject",
        ],
    )
    apply.add_argument("target", type=Path, help="Report or proposal JSON file")
    apply.add_argument("--docset", type=Path, help="Document directory or manifest for a report")
    decision = apply.add_mutually_exclusive_group()
    decision.add_argument("--accept", action="store_true", help="Apply the reviewed patch")
    decision.add_argument("--reject", action="store_true", help="Discard the proposal")
    apply.add_argument("--patch", type=Path, help="Owner-edited patch for --accept")
    apply.add_argument("--json", action="store_true", help="Print structured results")
    facets = _command(
        doc_sub,
        "facets",
        summary="List document triggers and facets",
        does="List document triggers and facet summaries by dimension.",
        reads="Shipped document specifications. No config required.",
        writes="Standard output only.",
        lock="None.",
        exits="0 on success, 2 for an invalid filter or specification.",
        examples=["clutch doc facets", "clutch doc facets --dimension type", "clutch doc facets --trigger render --json"],
    )
    facets.add_argument("--dimension", help="Show facets in this dimension")
    facets.add_argument("--trigger", help="Show this trigger and applicable facets (draft and fold aliases accepted)")
    facets.add_argument("--json", action="store_true", help="Print JSON")
    render = _command(
        doc_sub,
        "render",
        summary="Render a Markdown document",
        does="Render themed HTML or PDF, or pass through Markdown unchanged.",
        reads="UTF-8 Markdown, theme CSS and optional workspace.yaml. PDF requires documents.render.pdf.",
        writes="HTML or PDF beside the input by default. Markdown goes to stdout unless --out is set.",
        lock="None.",
        exits="0 on success, 2 for invalid inputs, configuration or conversion failure.",
        examples=["clutch doc render docs/plan.md", "clutch doc render docs/plan.md --format html --theme dark --out plan.html", "clutch doc render docs/plan.md --format pdf --workspace ./workspace"],
    )
    render.add_argument("input", type=Path, help="Markdown source")
    render.add_argument("--format", default="html", help="html (default), markdown or pdf")
    render.add_argument("--theme", help="HTML or PDF theme (default light)")
    render.add_argument("--out", type=Path, help="Destination file")
    render.add_argument("--workspace", type=Path, metavar="DIR", help="Read workspace.yaml here (defaults to CLUTCH_WORKSPACE)")
    render.add_argument("--json", action="store_true", help="Print the result as JSON")
    status = _command(
        doc_sub,
        "status",
        summary="Check document and render artifact drift",
        does="Compare derived documents and Stage 0 artifacts with their recorded hashes.",
        reads="Explicit paths or docs/ under the current directory or workspace and its active projects. No config required.",
        writes="Standard output only.",
        lock="None.",
        exits="0 on success including drift or no sets, 2 for invalid inputs or unreadable documents.",
        examples=["clutch doc status", "clutch doc status --json", "clutch doc status --workspace ./workspace --project demo"],
    )
    status.add_argument("paths", nargs="*", type=Path, metavar="PATH", help="Search these directories or docset.yaml files instead of default roots")
    status.add_argument("--workspace", type=Path, metavar="DIR", help="Use this workspace (defaults to CLUTCH_WORKSPACE)")
    status.add_argument("--project", metavar="SLUG", help="Limit workspace discovery to one active project")
    status.add_argument("--json", action="store_true", help="Print JSON")
    service = sub.add_parser(
        "service",
        help="Inspect and control the per-user service",
        description="Inspect and control the per-user service. Subcommands: ping, serve, status, stop.",
        epilog="Examples:\nclutch service ping",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    service_sub = service.add_subparsers(dest="service_verb", required=True)
    ping = _command(
        service_sub,
        "ping",
        summary="check the per-user service and start it with --start",
        does="Check the per-user service and start it with --start.",
        reads="Per-user service socket.",
        writes="JSON to stdout. Service files on startup.",
        lock="No checkout lock.",
        exits="0 on success; 2 on service error.",
        examples=["clutch service ping --start"],
    )
    service_serve = _command(
        service_sub,
        "serve",
        summary="run the per-user service in the foreground",
        does="Run until service stop or Ctrl-C. Use --serve to process registered projects and --http for the read-only loopback dashboard.",
        reads="Per-user database, dashboard bundle and workspace settings.",
        writes="Database, service socket and workspace queue views. With --serve, worktrees, evidence and merged commits.",
        lock="Per-user service lock.",
        exits="0 on shutdown or Ctrl-C, 2 on invalid address, bind or service error.",
        examples=["clutch service serve --http 127.0.0.1:8787", "clutch service serve --serve --workspace ~/work"],
    )
    service_serve.add_argument("--serve", action="store_true", help="Run the impromptu and roadmap queues")
    service_serve.add_argument("--http", metavar="HOST:PORT", help="Loopback HTTP address")
    service_serve.add_argument("--workspace", type=Path, metavar="DIR", help="Workspace directory (defaults to CLUTCH_WORKSPACE)")
    status = _command(
        service_sub,
        "status",
        summary="show service, projects and tickets",
        does="Show service, projects and tickets. Filter projects with --active-only and tickets with --project SLUG.",
        reads="Per-user service socket.",
        writes="JSON to stdout. Service files on startup.",
        lock="No checkout lock.",
        exits="0 on success; 2 on service error.",
        examples=["clutch service status --project demo"],
    )
    _command(
        service_sub,
        "stop",
        summary="stop the per-user service if running",
        does="Stop the per-user service if running.",
        reads="Per-user service socket.",
        writes="Shutdown request and JSON or a message if already stopped.",
        lock="No checkout lock.",
        exits="0 on success; 2 on service error.",
        examples=["clutch service stop"],
    )
    installation = sub.add_parser(
        "self",
        help="Manage the global Clutch installation",
        description="Manage the global Clutch installation. Subcommands: upgrade.",
        epilog="Examples:\nclutch self upgrade --from 0.8.0",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    upgrade = _command(
        installation.add_subparsers(dest="self_verb", required=True),
        "upgrade",
        summary="upgrade the global tool and restart the per-user service",
        does="Drain the per-user service, close DuckDB, upgrade the global Clutch tool environment from --from PATH_OR_VERSION, and restart the service.",
        reads="Local checkout or package version and per-user service socket.",
        writes="Global tool environment, service files and JSON to stdout.",
        lock="No checkout lock.",
        exits="0 on success, 2 on invalid source, service or installer error.",
        examples=["clutch self upgrade --from 0.8.0"],
    )
    upgrade.add_argument("--from", dest="source", required=True, metavar="PATH_OR_VERSION", help="local checkout path or package version to install")
    project = sub.add_parser(
        "project",
        help="Register and list projects",
        description="Register and list projects. Subcommands: add, list.",
        epilog="Examples:\nclutch project add ./demo",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    project_sub = project.add_subparsers(dest="project_verb", required=True)
    add = _command(
        project_sub,
        "add",
        summary="register a project and auto-detect its check profile for --workspace",
        does="Register a project and auto-detect its check profile. Use --workspace DIR or CLUTCH_WORKSPACE to save workspace.yaml. Override the slug and branch with --slug and --branch. Defaults are the directory name and main.",
        reads="Per-user service socket and root path.",
        writes="JSON to stdout. Service files on startup and project registration. With --workspace or CLUTCH_WORKSPACE, workspace.yaml outside the project.",
        lock="No checkout lock.",
        exits="0 on success; 2 on service error.",
        examples=["clutch project add ./demo --workspace ./workspace"],
    )
    project_list = _command(
        project_sub,
        "list",
        summary="list registered projects",
        does="List registered projects. Use --active-only to select active projects.",
        reads="Per-user service socket.",
        writes="JSON to stdout. Service files on startup.",
        lock="No checkout lock.",
        exits="0 on success; 2 on service error.",
        examples=["clutch project list --active-only"],
    )
    ping.add_argument("--start", action="store_true")
    status.add_argument("--project", metavar="SLUG")
    status.add_argument("--active-only", action="store_true")
    add.add_argument("root_path", type=Path)
    add.add_argument("--workspace", type=Path, metavar="DIR", help="workspace directory (defaults to CLUTCH_WORKSPACE)")
    add.add_argument("--slug")
    add.add_argument("--branch", default="main")
    project_list.add_argument("--active-only", action="store_true")

    mcp_group = sub.add_parser(
        "mcp",
        help="run the MCP server",
        description="Subcommands: serve, hook-repo. Run MCP read, ticket, Suggestion Box, and detached engine-control tools; serve the MCP App resource ui://clutch/dashboard.html and tools clutch_open_dashboard, clutch_app_snapshot, and clutch_app_stats.",
        epilog="Examples:\nclutch mcp serve\n  Serve MCP over stdio.\nclutch mcp hook-repo\n  Record the active workspace from hook input.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    mcp_sub = mcp_group.add_subparsers(dest="mcp_verb", required=True)
    mcp_serve = _command(
        mcp_sub,
        "serve",
        summary="serve MCP tools over stdio",
        does="Serve read, ticket, Suggestion Box, and detached engine-control MCP tools and prompts over stdio, including the MCP App resource ui://clutch/dashboard.html and tools clutch_open_dashboard, clutch_app_snapshot, and clutch_app_stats. --check verifies the dashboard and tools without reading stdin.",
        reads="Repository config, tickets, journal, evidence, project index and git state.",
        writes="Tickets, Suggestion Box, control inbox, detached engine output, and rebuildable journal cache.",
        lock="Per-tool domain locks; no lock held by the stdio server.",
        exits="0 on EOF, interruption or successful --check; 2 on refusal.",
        examples=["clutch mcp serve", "clutch mcp serve --check"],
    )
    mcp_serve.add_argument("--check", action="store_true")
    _command(
        mcp_sub,
        "hook-repo",
        summary="record the active workspace",
        does="Read Antigravity hook input and remember its first Clutch workspace.",
        reads="Hook JSON on stdin and the remembered repository; no config.",
        writes="The remembered repository when changed and JSON to stdout.",
        lock="None.",
        exits="0, including invalid input or I/O errors.",
        examples=["clutch mcp hook-repo"],
    )

    view = sub.add_parser(
        "view",
        help="show read-only engine views",
        description="Show read-only views of engine state.",
        epilog="Examples:\nclutch view status\n  Show the journal projection.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    view_sub = view.add_subparsers(dest="view_verb", required=True)
    watch = _command(
        view_sub,
        "watch",
        summary="read-only live engine view",
        does="Print a live text view of configured host state, refreshing every three seconds until Ctrl-C; --once prints one view.",
        reads="Config, journal, engine log, tickets, git state and process list.",
        writes="Nothing.",
        lock="None; works while an engine holds the writer lock.",
        exits="0 when stopped or printed; 2 on refusal.",
        examples=["clutch view watch", "clutch view watch --once"],
    )
    watch.add_argument("--once", action="store_true")
    snapshot = _command(
        view_sub,
        "snapshot",
        summary="read-only JSON snapshot",
        does="Print the extension snapshot as JSON with configurable merged, resolved box and step limits (default 20); use all for full history.",
        reads="Config, journal, journal cache, engine log, lockfiles, box, tickets and git state.",
        writes="Updates the rebuildable journal cache under the state directory.",
        lock="None.",
        exits="0 when printed; 2 on refusal.",
        examples=["clutch view snapshot", "clutch view snapshot --merged-limit all"],
    )
    for name in ("merged", "resolved-box", "steps"):
        snapshot.add_argument(f"--{name}-limit", type=_history_limit, metavar="N|all")
    status_parser = _command(
        view_sub,
        "status",
        summary="project current state from the journal (read-only)",
        does="Print the journal projection of section 10.3, including overdue retro and calibration reminders; these run only when invoked. Show up to 20 resolved Suggestion Box rows by default; --resolved-box-limit N|all changes the limit, and --short forces zero resolved rows and omits tombstones and the scorecard.",
        reads="Config, journal, box, retro spec, HEAD and committed checks records.",
        writes="Nothing.",
        lock="None.",
        exits="0 when printed; 2 on refusal.",
        examples=["clutch view status", "clutch view status --short", "clutch view status --resolved-box-limit all"],
    )
    status_parser.add_argument("--resolved-box-limit", type=_history_limit, metavar="N|all", help="Resolved box rows (default 20); all includes full history.")
    status_parser.add_argument("--short", action="store_true", help="Omit resolved Suggestion Box entries, tombstones and scorecard.")
    stats = _command(
        view_sub,
        "stats",
        summary="project journal health over a window (read-only)",
        does="Print a health and efficiency projection over a time or ticket window, or compare periods with --split; --json prints JSON and --tree the extension's tree.",
        reads="Config, journal, engine log and rotated backups, tickets and committed checks records.",
        writes="Nothing.",
        lock="None.",
        exits="0 when printed; 2 on refusal (a bad window or split).",
        examples=["clutch view stats", "clutch view stats --window 3d --json", "clutch view stats --split 2026-11-20T05:08:40+00:00 --json"],
    )
    stats.add_argument("--window", default="7d")
    stats.add_argument("--split", default=None, help="Split journal metrics before and after an ISO-8601 timestamp with timezone.")
    stats.add_argument("--json", action="store_true")
    stats.add_argument("--tree", action="store_true")
    event_parser = _command(
        view_sub,
        "events",
        summary="stream or wait once for actionable engine changes",
        does="Stream changes after a silent baseline; --once returns JSON, optionally resuming with --cursor and waiting up to --timeout seconds.",
        reads="Config, journal, engine log and clutch lockfile.",
        writes="Nothing.",
        lock="None; works while an engine holds the writer lock.",
        exits="0 on completion or Ctrl-C; 2 on invalid options or cursor.",
        examples=["clutch view events", "clutch view events --once --timeout 300"],
    )
    event_parser.add_argument("--once", action="store_true")
    event_parser.add_argument("--cursor", default=None)
    event_parser.add_argument("--timeout", type=float, default=None)
    host = sub.add_parser(
        "host",
        help="check and set up the host checkout",
        description="Check host setup, install the Antigravity plugin and locate host guides.",
        epilog="Examples:\nclutch host doctor\n  Inspect host setup.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    host_sub = host.add_subparsers(dest="host_verb", required=True)
    _command(
        host_sub,
        "docs",
        summary="print installed host guide paths",
        does="Print the path and purpose of each host guide shipped in the installed package.",
        reads="Nothing; no config.",
        writes="Nothing.",
        lock="None.",
        exits="0.",
        examples=["clutch host docs"],
    )
    _command(
        host_sub,
        "doctor",
        summary="inspect setup without changing state",
        does="Check setup, parallel provider concurrency, graphics judge independence and panel provider concurrency, printing PASS or FAIL rows and WARN rows for overdue retro and calibration and Antigravity plugin drift; retro and calibration run only when invoked.",
        reads="Config, git, the writer lock, journal and optional Antigravity MCP configuration.",
        writes="Nothing.",
        lock="None; probes the writer lock and fails while another process holds it.",
        exits="0 when every check passes; 2 when any fails.",
        examples=["clutch host doctor"],
    )
    antigravity_parser = _command(
        host_sub,
        "antigravity",
        summary="install Antigravity plugin or workspace skills",
        does="Install or refresh the ClutchWork plugin, or install workspace skills; --verify checks installed plugin files.",
        reads="Packaged logo and HOME unless a target is supplied; no config.",
        writes="Plugin files or workspace skills.",
        lock="None.",
        exits="0 on installation and successful verification; 2 for incompatible options, verification failure or missing HOME.",
        examples=["clutch host antigravity", "clutch host antigravity --workspace", "clutch host antigravity --verify"],
    )
    antigravity_parser.add_argument("--plugin-dir", type=Path, default=None)
    antigravity_parser.add_argument("--workspace", action="store_true")
    antigravity_parser.add_argument("--verify", action="store_true")
    prompt = sub.add_parser(
        "prompt",
        help="render an operator prompt",
        description="Render prompts for operators.",
        epilog="Examples:\nclutch prompt diagnose example\n  Diagnose the example ticket.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    prompt_sub = prompt.add_subparsers(dest="kind", required=True)
    for kind in ask.KINDS:
        example = f"clutch prompt {kind}" + ("" if ask.TAKES[kind] in ("none", "files") else " example")
        command = _command(
            prompt_sub,
            kind,
            summary=ask.DESCRIPTIONS[kind],
            does=ask.DESCRIPTIONS[kind],
            reads="Config, prompt templates and relevant ticket or state data.",
            writes="Nothing; prints the prompt.",
            lock="None.",
            exits="0 on success; 2 on refusal.",
            examples=[example],
        )
        command.add_argument("stems", nargs="*", metavar="files" if ask.TAKES[kind] == "files" else "stems")
    host_prompt = _command(
        prompt_sub,
        "host",
        summary="render a host prompt",
        does="Render a named host prompt.",
        reads="Config and host prompt files.",
        writes="Prompt to stdout.",
        lock="None.",
        exits="0 on success; 2 on refusal.",
        examples=["clutch prompt host notes example"],
    )
    host_prompt.add_argument("name")
    host_prompt.add_argument("stems", nargs="*")
    _command(
        prompt_sub,
        "list",
        summary="list available prompts",
        does="List engine and host prompts.",
        reads="Config and host prompt files.",
        writes="Catalog to stdout and problems to stderr.",
        lock="None.",
        exits="0 on success; 2 on invalid host prompts.",
        examples=["clutch prompt list"],
    )
    help_parser = _command(
        sub,
        "help",
        summary="show command help and examples",
        does="Print help for a command path.",
        reads="Command parser definitions.",
        writes="Help to stdout.",
        lock="None.",
        exits="0 on success; 2 for an unknown command.",
        examples=["clutch help roadmap author"],
    )
    help_parser.add_argument("command", nargs="*")
    provider = sub.add_parser(
        "provider",
        help="install and probe provider CLIs",
        description="Install or report provider CLIs and probe declared providers' models.",
        epilog="Examples:\nclutch provider install\n  Report provider CLIs.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    provider_sub = provider.add_subparsers(dest="provider_verb", required=True)
    install = _command(
        provider_sub,
        "install",
        summary="install provider CLIs into the host project as pnpm dev dependencies",
        does="Install named provider CLIs as pnpm dev dependencies, then report their package, location and version; with no names, report every adapter, including providers installed outside pnpm.",
        reads="Provider CLI --version output from node_modules/.bin or PATH; no config.",
        writes="With names, package.json, pnpm-lock.yaml, pnpm-workspace.yaml and node_modules/ through pnpm; otherwise nothing.",
        lock="None.",
        exits="0 when installed or reported; 2 on refusal (unknown or non-pnpm provider, pnpm missing, pnpm add failed, or CLI printed no version after install).",
        examples=["clutch provider install", "clutch provider install claude codex"],
    )
    install.add_argument("providers", nargs="*")
    probe = _command(
        provider_sub,
        "probe",
        summary="probe declared providers",
        does="Probe each distinct model of named declared providers, or every declared provider, and print each result.",
        reads="Config and declared provider CLIs.",
        writes="Nothing kept; scratch prompts under <state_dir>/evidence/scratch/ are removed after each call.",
        lock="None.",
        exits="0 when every probe answers; 1 on probe or provider setup failure; 2 for an undeclared provider or refusal.",
        examples=["clutch provider probe", "clutch provider probe claude"],
    )
    probe.add_argument("providers", nargs="*")
    config_parser = sub.add_parser(
        "config",
        help="create, check and migrate config.yaml",
        description="Suggest a config.yaml from provider CLIs, compare configured model names with those served, and migrate an older config schema.",
        epilog="Examples:\nclutch config init\n  Suggest a configuration.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    config_sub = config_parser.add_subparsers(dest="config_verb", required=True)
    init = _command(
        config_sub,
        "init",
        summary="print a suggested config.yaml from the provider CLIs found",
        does="Print a suggested config.yaml built from provider CLIs and their model names, validated with the real loader; --write creates it at the checkout root when absent.",
        reads="Provider CLIs in the project or on PATH and their model listings; claude resolves each alias with a small model call. No config is needed.",
        writes="Nothing; with --write, config.yaml.",
        lock="None.",
        exits="0 when printed or written; 2 on refusal (no provider CLI, invalid suggestion, or config.yaml already exists with --write).",
        examples=["clutch config init", "clutch config init --write"],
    )
    init.add_argument("--write", action="store_true")
    _command(
        config_sub,
        "update",
        summary="compare configured model names with provider listings",
        does="List model names served by declared providers and identify configured names as current, replaced, not served or unverified.",
        reads="Config and each declared provider CLI's model listing.",
        writes="Nothing.",
        lock="None.",
        exits="0 when every configured name is current; 1 when a suggestion was printed; 2 on refusal.",
        examples=["clutch config update"],
    )
    _command(
        config_sub,
        "migrate",
        summary="validate and migrate an older config",
        does="Validate the selected config and migrate schema_version: 0 to the current schema in place; a current config is a byte-identical no-op.",
        reads="The selected config (--config before the command, else config.yaml at the checkout root).",
        writes="Original bytes to <config>.bak, then the migrated config; nothing for a current config.",
        lock="None.",
        exits="0 when migrated or already current; 2 on refusal.",
        examples=["clutch config migrate", "clutch --config host.yaml config migrate"],
    )
    box = sub.add_parser(
        "box",
        help="file and settle Suggestion Box messages",
        description="File ideas into the Suggestion Box, settle its messages, and link critical clutch bugs and process gaps upstream.",
        epilog="Examples:\nclutch box triage\n  Settle pending messages.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    box_sub = box.add_subparsers(dest="box_verb", required=True)
    suggest = _command(
        box_sub,
        "suggest",
        summary="queue an idea for triage",
        does="With index.embed, show near-duplicates before filing. Confirm with --duplicate-of or file with --force. Exact repeats still fold together.",
        reads="Config and the box.",
        writes="A message under <state_dir>/box/; a journal reopen signal for a tombstoned message.",
        lock="None; files while a writer holds the lock.",
        exits="0 when filed, already present, counted or candidates shown. 2 on refusal.",
        examples=['clutch box suggest "Cache results" --threshold 0.9', 'clutch box suggest "Cache results" --duplicate-of box-000001-abcd1234', 'clutch box suggest "Cache results" --force'],
    )
    suggest.add_argument("summary")
    suggest.add_argument("--duplicate-of", metavar="box_id", help="Count this source against a pending message.")
    suggest.add_argument("--force", action="store_true", help="Skip the near-duplicate check.")
    suggest.add_argument("--threshold", type=float, help="Minimum cosine similarity from 0 to 1 (default 0.85).")
    triage_parser = _command(
        box_sub,
        "triage",
        summary="settle pending box messages",
        does=(
            "Reap interrupted runs, then make one sequential pass over named pending messages or all pending messages, "
            "settling each as author, tombstone or declined with a model call; refuse unknown ids before the pass. "
            "When an engine holds the lock, submit a request for its next idle point."
        ),
        reads="Config, the box, journal, tickets and git state.",
        writes="Decision records and authored tickets in commits, message resolutions and journal events, or an engine inbox request.",
        lock="Try writer lock; submit to a running engine if held.",
        exits="0 after the pass or submission; 2 on refusal.",
        examples=["clutch box triage", 'clutch box triage "<box id>"'],
    )
    triage_parser.add_argument("ids", nargs="*")
    dismiss = _command(
        box_sub,
        "dismiss",
        summary="dismiss box messages",
        does="Decline named messages as operator decisions without a model call; refuse unknown ids before settling any, and print already-resolved messages' resolutions.",
        reads="Config, the box and journal.",
        writes="tickets/decisions/declined-<id>.md records in commits and message resolutions.",
        lock="Writer lock.",
        exits="0 when dismissed or already resolved; 2 on refusal.",
        examples=["clutch box dismiss example"],
    )
    dismiss.add_argument("ids", nargs="+")
    issue_parser = _command(
        box_sub,
        "issue",
        summary="print a prefilled upstream issue link",
        does="Print a prefilled GitHub new-issue link for a critical clutch bug or a process gap; submit nothing.",
        reads="The --body file and, when it loads, config to scrub configured secrets.",
        writes="Nothing; prints the link.",
        lock="None.",
        exits="0 when printed; 2 on refusal (unknown or missing class, unreadable or empty body, or link over 3,000 bytes).",
        examples=['clutch box issue --class engine-stuck "<title>" --body body.md', 'clutch box issue --class process-gap "<title>" --body body.md'],
    )
    issue_parser.add_argument("--class", dest="issue_class", default=None, help=", ".join(issue.CLASSES))
    issue_parser.add_argument("title")
    issue_parser.add_argument("--body", type=Path, required=True)
    context_parser = sub.add_parser(
        "context",
        help="suggest ticket context",
        description="Suggest ticket context. Subcommands: suggest.",
        epilog="Examples:\nclutch context suggest my-ticket\n  Suggest ticket context.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    context_sub = context_parser.add_subparsers(dest="context_verb", required=True)
    context_suggest = _command(
        context_sub,
        "suggest",
        summary="suggest ticket context",
        does="Suggest files and sections for a ticket.",
        reads="The ticket file and Parquet tables under ~/.local/share/clutch/indexes/<project_id>/ (sidecar.duckdb is optional).",
        writes="Nothing; prints suggestions.",
        lock="None; read-only, works while serve runs.",
        exits="0 suggested or none; 1 none with --require; 2 refused, no_index or index_unreadable.",
        examples=["clutch context suggest my-ticket", "clutch context suggest my-ticket --require"],
    )
    context_suggest.add_argument("stem")
    context_suggest.add_argument("--require", action="store_true", help="Exit 1 when no selectors are suggested.")
    index_parser = sub.add_parser(
        "index",
        help="build and query the project index",
        description="Build and query the project index. Subcommands: build, query.",
        epilog="Examples:\nclutch index build\n  Build the project index.\nclutch index query topic\n  Search the project index.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    index_sub = index_parser.add_subparsers(dest="index_verb", required=True)
    _command(
        index_sub,
        "build",
        summary="build the project index",
        does="Build or refresh the project index.",
        reads="Config, tracked files, git history, evidence store, Suggestion Box and index.embed command output.",
        writes="Parquet tables and sidecar.duckdb under ~/.local/share/clutch/indexes/<project_id>/.",
        lock="Writer lock.",
        exits="0 built; 1 built with findings; 2 not built or refused.",
        examples=["clutch index build"],
    )
    index_query = _command(
        index_sub,
        "query",
        summary="search the project index",
        does="Search indexed repository chunks by topic.",
        reads="Parquet tables and sidecar.duckdb under ~/.local/share/clutch/indexes/<project_id>/ and index.embed command output.",
        writes="Nothing to the index; prints matches.",
        lock="None; read-only, works while serve runs.",
        exits="0 found or none; 2 invalid_input, no_index, index_unreadable or fulltext_unavailable.",
        examples=["clutch index query topic", "clutch index query topic --limit 5"],
    )
    index_query.add_argument("text")
    index_query.add_argument("--limit", type=int, default=10)
    meta_parser = sub.add_parser(
        "meta",
        help="maintain file metadata",
        description="Maintain metadata on configured files. Subcommands: refresh, check, fill.",
        epilog="Examples:\nclutch meta check\n  Check configured files.\nclutch meta fill tests/\n  Fill metadata.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    meta_sub = meta_parser.add_subparsers(dest="meta_verb", required=True)
    for verb in ("refresh", "check", "fill"):
        command = _command(
            meta_sub,
            verb,
            summary=f"{verb} file metadata",
            does=f"{verb.capitalize()} metadata on configured files.",
            reads="Config, tracked files and HEAD.",
            writes="Metadata blocks." if verb in ("refresh", "fill") else "Nothing; prints findings.",
            lock={"refresh": "None.", "fill": "Writer lock.", "check": "None."}[verb],
            exits="0 on success; 1 for findings; 2 on refusal.",
            examples=[f"clutch meta {verb} tests/"],
        )
        command.add_argument("paths", nargs="*")
    roadmap = sub.add_parser(
        "roadmap",
        help="maintain roadmap tickets",
        description="Maintain and inspect roadmap releases and tickets. Subcommands: author, status, merged, fold.",
        epilog="Examples:\nclutch roadmap status\n  Show roadmap progress.\nclutch roadmap author --ahead 2\n  Author ready rows.\nclutch roadmap merged example\n  Check a ticket.\nclutch roadmap fold docs/plan.md\n  Fold a settled plan.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    roadmap_sub = roadmap.add_subparsers(dest="roadmap_verb", required=True)
    fold = _command(
        roadmap_sub,
        "fold",
        summary="fold settled plans into the workspace roadmap",
        does="Update project rows and flag affected tickets for review.",
        reads="Plan paths, project indexes and service state.",
        writes="Roadmap rows, dependencies, provenance, review status and workspace roadmap.md unless --dry-run.",
        lock="No checkout lock.",
        exits="0 on success, 2 on refusal.",
        examples=["clutch roadmap fold docs/plan.md", "clutch roadmap fold --dry-run docs/plan.md"],
    )
    fold.add_argument("paths", nargs="+", metavar="PATH", help="Markdown files under project or workspace docs/")
    fold.add_argument("--workspace", type=Path, metavar="DIR", help="workspace outside project roots")
    fold.add_argument("--milestone", metavar="NAME", help="override plan milestones")
    fold.add_argument("--dry-run", action="store_true", help="preview changes without writing")
    author = _command(
        roadmap_sub,
        "author",
        summary="author ready roadmap rows",
        does="Author ready roadmap rows and maintain links.",
        reads="Roadmap, tickets, journal and config.",
        writes="Tickets and roadmap links in commits; journal state.",
        lock="Writer lock.",
        exits="0 on success; 2 on refusal.",
        examples=["clutch roadmap author --ahead 2"],
    )
    author.add_argument("--ahead", type=int, default=None, help="open rows to keep authored ahead (default: config roadmap.ahead)")
    _command(
        roadmap_sub,
        "status",
        summary="show read-only roadmap progress",
        does="Show roadmap progress and waiting rows.",
        reads="Roadmap, tickets and journal.",
        writes="Nothing; prints progress.",
        lock="None.",
        exits="0 on success; 2 on refusal.",
        examples=["clutch roadmap status"],
    )
    merged = _command(
        roadmap_sub,
        "merged",
        summary="check merged roadmap conditions",
        does="Check roadmap settlement and merge counts, with a parallel overlap filter and conflict-rerun cap check.",
        reads="Roadmap, tickets, journal and git history.",
        writes="Nothing; prints conditions.",
        lock="None.",
        exits="0 when conditions hold; 1 otherwise; 2 on refusal.",
        examples=["clutch roadmap merged example", "clutch roadmap merged --since v0.4.0 --at-least 10 --parallel"],
    )
    merged.add_argument("stems", nargs="*")
    merged.add_argument("--release")
    merged.add_argument("--priority", nargs="+", choices=PRIORITIES)
    merged.add_argument("--since")
    merged.add_argument("--at-least", type=int)
    merged.add_argument("--source")
    merged.add_argument("--unattended", action="store_true")
    merged.add_argument("--parallel", action="store_true")
    release = sub.add_parser(
        "release",
        help="bump, tag and publish releases",
        description="Bump, publish or ship a release. Subcommands: bump, publish, ship.",
        epilog="Examples:\nclutch release publish\n  Build the tagged release.\nclutch release ship\n  Ship the next minor release.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    release_sub = release.add_subparsers(dest="release_verb", required=True)
    bump = _command(
        release_sub,
        "bump",
        summary="bump, commit, and tag a local release without publishing",
        does="Bump the version with uv, write a changelog section, regenerate the committed Antigravity plugin bundle when present, commit the files, tag the release and journal a release signal; publish nothing.",
        reads="Config, git status of the version files and any committed Antigravity plugin bundle, the plugin manifest and logo, uv's next-version preview, existing tags and subjects merged since the previous release tag.",
        writes="pyproject.toml, uv.lock, CHANGELOG.md and any regenerated Antigravity plugin bundle in one commit, an annotated tag and one journal signal.",
        lock="Writer lock; refuses while another process holds it.",
        exits="0 when tagged; 2 on refusal (dirty version files, existing tag, uv failure or held lock).",
        examples=["clutch release bump --minor", "clutch release bump --patch"],
    )
    part = bump.add_mutually_exclusive_group(required=True)
    part.add_argument("--minor", dest="part", action="store_const", const="minor")
    part.add_argument("--patch", dest="part", action="store_const", const="patch")
    _command(
        release_sub,
        "publish",
        summary="build the tagged release and upload it when release.publish is true",
        does="Run configured release.pre_build commands before building the version tagged at HEAD into <state_dir>/dist and list artifacts; upload only with release.publish: true; never bump.",
        reads="Config, tracked tree git status, uv's version, HEAD and its tag, and the variable named by release.pypi_token.",
        writes="Wheel and sdist under <state_dir>/dist, emptied on each run; an upload when enabled; no commit, tag or journal event.",
        lock="Writer lock; refuses while another process holds it.",
        exits="0 when built (and uploaded when enabled); 2 on refusal (missing token, dirty tracked tree, missing or misplaced tag, pre-build or uv failure or held lock).",
        examples=["clutch release publish"],
    )
    _command(
        release_sub,
        "ship",
        summary="ship the next minor release",
        does="Bump the minor version, commit and tag, optionally publish, then run configured packages.",
        reads="Config, git state and version files.",
        writes="Release journal signal, version files, tag, packages and optional PyPI upload.",
        lock="Writer lock; refuses while held.",
        exits="0 on success; 2 on refusal.",
        examples=["clutch release ship"],
    )
    evidence = sub.add_parser(
        "evidence",
        help="inspect and normalize captured evidence",
        description="Inspect always-on evidence capture. Subcommands: show, schema, renormalize, coverage, captures, prune.",
        epilog="Examples:\nclutch evidence show llm/example/1/implement/0/1\nclutch evidence schema event\nclutch evidence renormalize\nclutch evidence coverage\nclutch evidence captures example\nclutch evidence prune --to-gb 1",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    evidence_sub = evidence.add_subparsers(dest="evidence_verb", required=True)
    show = _command(
        evidence_sub,
        "show",
        summary="show a captured call",
        does="Print start.json, end.json and stored normalized event lines (seq, t_ms, kind, native_type).",
        reads="Config and the selected evidence call.",
        writes="Stdout only.",
        lock="None.",
        exits="0 on success; 2 for an unknown key or unreadable store.",
        examples=["clutch evidence show llm/example/1/implement/0/1"],
    )
    show.add_argument("call_key")
    schema = _command(
        evidence_sub,
        "schema",
        summary="print an evidence JSON Schema",
        does="Print the generated JSON Schema for an evidence record.",
        reads="Evidence schema models.",
        writes="Stdout only.",
        lock="None.",
        exits="0 on success; 2 for an unknown record name or invalid config.",
        examples=["clutch evidence schema event"],
    )
    schema.add_argument("record", choices=("start", "end", "event"))
    renormalize = _command(
        evidence_sub,
        "renormalize",
        summary="rebuild normalized evidence views",
        does="Normalize stored raw stdout with current provider normalizers; count calls skipped for missing raw data, unfinished calls or unsupported providers and versions.",
        reads="Config, call envelopes, raw stdout and arrival times.",
        writes="Only normalized/*.json views and blobs under <state_dir>/evidence; preserves other normalizer ids. No journal event.",
        lock="None.",
        exits="0 on success; 2 for an unreadable store.",
        examples=["clutch evidence renormalize --prefix llm/example/"],
    )
    renormalize.add_argument("--prefix", default="", metavar="KEY_PREFIX")
    _command(
        evidence_sub,
        "coverage",
        summary="report normalized event coverage",
        does="Print known-event percentages and common unknown native types by provider and CLI version, and unknown-version skip counts.",
        reads="Config, call envelopes and normalized views.",
        writes="Stdout only.",
        lock="None.",
        exits="0 on success; 2 for an unreadable store.",
        examples=["clutch evidence coverage"],
    )
    captures = _command(
        evidence_sub,
        "captures",
        summary="list or print ticket captures",
        does="List captures for a ticket or print one named capture. Attempts start at attempt 0; spool run sequences appear as a leading run-<n>/ name segment.",
        reads="Config and capture pointers and blobs.",
        writes="Stdout only; no journal event.",
        lock="None.",
        exits="0 on success; 2 for invalid input or unreadable or missing capture.",
        examples=["clutch evidence captures example --attempt 1 --name implement/prompt.md"],
    )
    captures.add_argument("stem")
    captures.add_argument("--attempt", type=int)
    captures.add_argument("--name")
    prune = _command(
        evidence_sub,
        "prune",
        summary="delete oldest eligible evidence blobs",
        does="Prune eligible blobs to the requested size and print sizes before and after.",
        reads="Config, evidence blobs and records.",
        writes="Deletes eligible evidence blobs; records remain.",
        lock="Writer lock; refuses while held.",
        exits="0 on success; 2 for a negative target, held lock or unreadable store.",
        examples=["clutch evidence prune --to-gb 1"],
    )
    prune.add_argument("--to-gb", type=int, required=True, metavar="N")
    backups = sub.add_parser(
        "backup",
        help="Back up training data to Google Drive",
        description="Back up training data to Google Drive. Subcommands: install, setup, probe, run.",
        epilog="Examples:\nclutch backup setup\nclutch backup run --dry-run",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    backup_sub = backups.add_subparsers(dest="backup_verb", required=True)
    _command(
        backup_sub,
        "install",
        summary="Install rclone",
        does="Install rclone-bin with uv and report its version.",
        reads="Current Python environment.",
        writes="Installs into that environment.",
        lock="None.",
        exits="0 installed, 2 on failure.",
        examples=["clutch backup install"],
    )
    for action, description, writes in (
        ("setup", "Prompt for OAuth credentials and sign in to Google Drive.", "Private rclone config and remote folder."),
        ("probe", "Verify rclone version, config and remote access.", "Creates the remote folder if absent."),
    ):
        command = _command(
            backup_sub,
            action,
            summary=description,
            does=description,
            reads="Optional host config and per-user rclone config.",
            writes=writes,
            lock="None.",
            exits="0 verified, 2 on refusal.",
            examples=[f"clutch backup {action} --remote gdrive:clutch-training"],
        )
        command.add_argument("--remote", help="Override backup.remote for this command")
        command.add_argument("--rclone-config", type=Path, help="Use a private config outside the checkout")
    backup_run = _command(
        backup_sub,
        "run",
        summary="Append new training records",
        does="Back up all seven training kinds and print counts and destination.",
        reads="Config, evidence, git history, index, Suggestion Box and remote keys.",
        writes="Remote batches and indexes, optional evidence, local clone ID, cache and marker. Dry runs write none.",
        lock="None.",
        exits="0 on success, 2 if disabled or refused.",
        examples=["clutch backup run --dry-run", "clutch backup run --evidence --data-dir /data/clutch"],
    )
    backup_run.add_argument("--evidence", action="store_true", help="Include raw blobs and call records")
    backup_run.add_argument("--dry-run", action="store_true", help="Preview records without writing backup state or uploading")
    backup_run.add_argument("--data-dir", type=Path, metavar="PATH", help="Override the per-user data directory")
    from clutch.training import EVAL_SURFACES

    training = sub.add_parser(
        "training",
        help="export training data and evaluate review and triage routes",
        description="Export training data and evaluate review and triage routes from local evidence. Subcommands: export, eval.",
        epilog="Examples:\nclutch training export --out training-data --kinds review triage --holdout 100\nclutch training eval --route medium/review --holdout training-data/holdout.txt\nclutch training eval --route high/triage --holdout training-data/holdout.txt",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    training_sub = training.add_subparsers(dest="training_verb", required=True)
    export = _command(
        training_sub,
        "export",
        summary="export training records",
        does="Export labelled training records, including implement trajectories unless --no-trajectory is given and file_purposes when indexed paths match.",
        reads="Config, evidence, first-parent git commits, the optional index and, for triage labels, box messages and linked ticket states in state.duckdb.",
        writes="Requested JSONL files and optional holdout list under --out, replaced whole.",
        lock="None.",
        exits="0 on success; 2 when disabled, refused, or --require-records finds a requested kind empty.",
        examples=["clutch training export --out training-data --kinds ticket triage --since 2026-11-10 --require-records"],
    )
    export.add_argument("--out", type=Path, required=True)

    def export_date(value):
        try:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                raise ValueError(value)
            date.fromisoformat(value)
            return value
        except ValueError:
            raise argparse.ArgumentTypeError("expected a valid YYYY-MM-DD date") from None

    export.add_argument("--kinds", nargs="+", choices=("implement", "preference", "review", "diagnosis", "ticket", "conflict", "triage"), default=["implement", "preference", "review", "diagnosis"])
    export.add_argument("--since", type=export_date, metavar="DATE", help="include calls on or after YYYY-MM-DD")
    export.add_argument("--no-trajectory", action="store_false", dest="trajectory", help="omit implement tool-call trajectories")
    export.add_argument("--holdout", type=int, choices=range(101), default=0, metavar="PCT")
    export.add_argument("--require-records", action="store_true", help="refuse if any requested kind has no records")
    evaluation = _command(
        training_sub,
        "eval",
        summary="score a review or triage route against held-out records",
        does="Replay held-out review or triage prompts and print verdict agreement. Triage skips neutral labels.",
        reads="Config, holdout stems, evidence and first-parent git commits. Triage also reads Box messages and state.duckdb. Calls the selected model route.",
        writes="Report to stdout only; no journal, evidence records or engine log.",
        lock="None.",
        exits="0 on success; 2 when disabled, the route is invalid, the holdout is unreadable, provider setup fails or no held-out review or triage record was scored.",
        examples=[f"clutch training eval --route medium/{surface} --holdout training-data/holdout.txt" for surface in EVAL_SURFACES],
    )
    evaluation.add_argument("--route", choices=[f"{tier}/{surface}" for tier in TIERS for surface in EVAL_SURFACES], required=True)
    evaluation.add_argument("--holdout", type=Path, required=True)
    coverage = sub.add_parser(
        "coverage",
        help="build and check coverage reports",
        description="Build a coverage map or check coverage thresholds.",
        epilog="Examples:\nclutch coverage map\n  Build the coverage map.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    coverage_sub = coverage.add_subparsers(dest="coverage_verb", required=True)
    _command(
        coverage_sub,
        "map",
        summary="build the coverage map",
        does="Run review.coverage_map.argv and map covered source files to the tests that ran them for requisition review.",
        reads="Config (review.coverage_map), the command's JSON report and the main commit.",
        writes="<state_dir>/coverage-map.json, replaced whole; deletes the configured report before and after the run.",
        lock="None.",
        exits="0 on success; 2 on refusal (invalid config, missing setting, failed command or missing or invalid report).",
        examples=["clutch coverage map"],
    )
    covgate = _command(
        coverage_sub,
        "gate",
        summary="check a coverage JSON report against thresholds",
        does="Run the unit-test command after -- in the invocation directory, then check its fresh coverage report and print each threshold failure.",
        reads="Gate file (--gate, default test-gate.toml) and report (--report, default coverage.json), relative to the invocation directory; no config.",
        writes="Nothing itself; deletes the report before the run.",
        lock="None.",
        exits="0 on coverage pass; 1 on threshold failures; 2 on refusal; otherwise the command's own nonzero code.",
        examples=["clutch coverage gate -- python -m pytest tests/unit --cov=clutch --cov-report=json:coverage.json"],
    )
    covgate.add_argument("--gate", type=Path, default=Path("test-gate.toml"))
    covgate.add_argument("--report", type=Path, default=Path("coverage.json"))
    covgate.add_argument("command", nargs=argparse.REMAINDER)
    ticket = sub.add_parser(
        "ticket",
        help="author and maintain tickets",
        description="Author, validate, review, order, confirm and reject tickets.",
        epilog="Examples:\nclutch ticket lint example\n  Validate a ticket.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ticket_sub = ticket.add_subparsers(dest="ticket_verb", required=True)
    new = _command(
        ticket_sub,
        "new",
        summary="create and lint a ticket skeleton",
        does="Create and lint a ticket skeleton; bugs require evidence and graphics can include reference and input files.",
        reads="Evidence, reference and input files; no config is needed.",
        writes="Ticket file and copied evidence or graphics files; no journal or git state.",
        lock="None.",
        exits="0 when authored; 2 on refusal.",
        examples=["clutch ticket new add-widget", "clutch ticket new fix-crash --kind bug --evidence crash.txt", "clutch ticket new hero --kind graphics --reference mock.png --input product.png"],
    )
    new.add_argument("stem")
    new.add_argument("--kind", choices=KINDS, default="feature")
    new.add_argument("--evidence", nargs="+", metavar="PATH")
    new.add_argument("--reference", nargs="+", metavar="PATH")
    new.add_argument("--input", nargs="+", metavar="PATH")
    lint = _command(
        ticket_sub,
        "lint",
        summary="validate tickets without writing",
        does="Validate tickets and graphics judge independence without running them.",
        reads="Tickets, journal (the main checkout's in a linked worktree), evidence paths from git and config.",
        writes="Nothing.",
        lock="None.",
        exits="0 when valid; 1 for findings; 2 for a missing named ticket or unreadable tickets directory.",
        examples=["clutch ticket lint add-widget"],
    )
    lint.add_argument("stems", nargs="*")
    review = _command(
        ticket_sub,
        "review",
        summary="review a committed ticket",
        does="Review each named ticket on main with a model.",
        reads="Tickets, journal, git state and config.",
        writes="Journal verdicts; provisional reviews with unmerged dependencies are printed only.",
        lock="None.",
        exits="0 on approve; 1 on snag or rma; 2 on refusal.",
        examples=["clutch ticket review add-widget"],
    )
    review.add_argument("stems", nargs="+")
    ordering = _command(
        ticket_sub,
        "order",
        summary="edit ticket priority or ordering",
        does="Edit priority and runs-before ordering in the working tree.",
        reads="Ticket, journal and lock holder.",
        writes="Ticket in the working tree.",
        lock="None.",
        exits="0 when edited; 2 on refusal.",
        examples=["clutch ticket order add-widget --priority P0", "clutch ticket order add-widget --runs-before"],
    )
    ordering.add_argument("stem")
    ordering.add_argument("--priority", choices=PRIORITIES)
    ordering.add_argument("--runs-before", nargs="*", metavar="STEM")
    for verb in ("confirm", "reject"):
        does = (
            "Keep each draft or Reject-queue stem, resetting its caps; refuse running stems, stems outside those states and unchanged repeat keeps without --extension."
            if verb == "confirm"
            else "Reject each stem, stamp and commit it, journal the kill and file failure reports for confirmed dependents; refuse running and settled stems."
        )
        verdict = _command(
            ticket_sub,
            verb,
            summary=f"{verb} a draft or Reject-queue ticket",
            does=does + " A person answers y at a terminal unless --yes or --extension is given.",
            reads="Tickets, journal, git state and config.",
            writes=(
                "A clutch(<stem>): confirmed commit and draft_confirmed signal or reject_verdict keep signal; "
                if verb == "confirm"
                else "A clutch(<stem>): rejected commit, reject_verdict kill with optional --reason and rejected events and dependent box messages; "
            )
            + "with drain or serve running, submit a verdict request instead. Acceptance is not completion; serve applies ticket verdicts during active Check or model work.",
            lock="Writer lock; publish to a running drain or serve holding it, refuse any other holder.",
            exits="0 when applied or submitted; 1 when the prompt is not answered y; 2 on refusal.",
            examples=[f"clutch ticket {verb} add-widget", f"clutch ticket {verb} --yes add-widget"] + (['clutch ticket reject --yes --reason "scope too wide" add-widget'] if verb == "reject" else []),
        )
        verdict.add_argument("stems", nargs="+")
        verdict.add_argument("--yes", action="store_true")
        verdict.add_argument("--extension", action="store_true")
        if verb == "reject":
            verdict.add_argument("--reason")
    engine = sub.add_parser(
        "engine",
        help="run and control the engine",
        description="Run tickets, control a running engine, and run retros and estimate calibrations only when invoked; view status and host doctor report overdue maintenance.",
        epilog="Examples:\nclutch engine drain\n  Run eligible tickets.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    engine_sub = engine.add_subparsers(dest="engine_verb", required=True)
    dr = _command(
        engine_sub,
        "drain",
        summary="run eligible tickets to quiescence",
        does="Run every eligible ticket to quiescence.",
        reads="Config, tickets and journal.",
        writes="Ticket commits, journal events and engine state; --detach appends to <state_dir>/drain.out in its own session.",
        lock="Writer lock; the child takes it with --detach.",
        exits="0 at quiescence; 1 when halted or killed; 2 on refusal.",
        examples=["clutch engine drain", "clutch engine drain --detach"],
    )
    dr.add_argument("--detach", action="store_true", help="run in its own session and append to <state_dir>/drain.out")
    dr.add_argument("--parked", action="append", default=[], metavar="STEM", help="a stem the handing-off parent drain parked (set by the self-upgrade re-exec)")
    dr.add_argument("--deadline", type=datetime.fromisoformat, default=None, help="deadline set by the self-upgrade re-exec")
    dr.add_argument("--stop-lifecycle", help=argparse.SUPPRESS)
    sv = _command(
        engine_sub,
        "serve",
        summary="run the continuous daemon",
        does="Run file-backed tickets until engine stop, engine kill or a signal. --workspace runs registered projects until service stop or Ctrl-C. CLUTCH_WORKSPACE selects this mode when both --config and checkout config.yaml are absent.",
        reads="Checkout config, tickets and journal, or workspace settings and DuckDB queues.",
        writes="Ticket commits and engine state, plus the checkout journal or workspace database, evidence and queue views.",
        lock="Checkout writer lock or per-user service lock in workspace mode.",
        exits="0 after kill, stop or a signal, or confirmed detached startup; 1 when a component fails; 2 on refusal or startup timeout.",
        examples=["clutch engine serve", "clutch engine serve --detach", "clutch engine serve --workspace ~/work --detach"],
    )
    sv.add_argument("--workspace", type=Path, metavar="DIR", help="Run workspace queues through the per-user service")
    sv.add_argument("--detach", action="store_true", help="Start workspace processing over RPC, or detach the checkout daemon and append to <state_dir>/serve.out")
    run = _command(
        engine_sub,
        "run",
        summary="drive one ticket through the pipeline",
        does="Drive one ticket through every stage.",
        reads="Config, ticket and journal.",
        writes="Ticket commits, journal events and engine state.",
        lock="Writer lock.",
        exits="0 when merged; 1 for a non-ok terminal; 2 on refusal.",
        examples=["clutch engine run example"],
    )
    run.add_argument("stem")
    _command(
        engine_sub,
        "stop",
        summary="finish active work and exit",
        does="Request a running drain or serve to finish its ticket, admit nothing new and exit; refuse when nothing runs or a non-engine holder has the lock.",
        reads="Engine lock and state.",
        writes="A stop request.",
        lock="Writer lock only to probe.",
        exits="0 when submitted; 2 on refusal.",
        examples=["clutch engine stop"],
    )
    _command(
        engine_sub,
        "pause",
        summary="pause ticket admission",
        does="Ask a running drain or serve to admit no new ticket until engine resume; print nothing running to pause when idle; refuse a non-engine lock holder.",
        reads="Engine lock and state.",
        writes="A pause request to <state_dir>/control/inbox/ when an engine runs.",
        lock="Writer lock only to probe.",
        exits="0 when submitted or nothing runs; 2 on refusal.",
        examples=["clutch engine pause"],
    )
    _command(
        engine_sub,
        "resume",
        summary="release the current hold",
        does=(
            "Ask a running drain or serve to release its current advertised hold (pause, storm trip or red streak); "
            "print nothing running to resume when idle; refuse if no hold is advertised or a non-engine holder has the lock."
        ),
        reads="Engine lock and state.",
        writes="A resume request to <state_dir>/control/inbox/ when an engine runs.",
        lock="Writer lock only to probe.",
        exits="0 when submitted or nothing runs; 2 on refusal.",
        examples=["clutch engine resume"],
    )
    _command(
        engine_sub,
        "kill",
        summary="abort active work and stop",
        does="Ask a running drain or serve to stop at the next safe point, aborting its running ticket; refuse when nothing runs or a non-engine holder has the lock.",
        reads="Engine lock and state.",
        writes="A kill request to <state_dir>/control/inbox/.",
        lock="Writer lock only to probe.",
        exits="0 when submitted; 2 on refusal.",
        examples=["clutch engine kill"],
    )
    _command(
        engine_sub,
        "retro",
        summary="run or queue a retro report",
        does="Run a retro report only when invoked, now or queued on a running drain or serve; view status and host doctor report overdue retros. Refuse a non-engine lock holder.",
        reads="Config, journal, tickets and engine state.",
        writes="A committed tickets/retro/NNNNNN.md report or a retro request to <state_dir>/control/inbox/.",
        lock="Writer lock, or queue on the running engine.",
        exits="0 when committed, nothing merged since the last report, or queued; 1 when no report is committed; 2 on refusal.",
        examples=["clutch engine retro"],
    )
    _command(
        engine_sub,
        "calibrate",
        summary="journal actual Implement minutes against ticket estimates",
        does=(
            "Compute, per provider and model, the run count, median estimate, and median and 90th-percentile actual minutes "
            "of the last calibration.every completed Implement calls; journal them as an estimate_calibration signal and print the table. Run only when invoked; view status and host doctor report overdue calibration."
        ),
        reads="Config, journal, and tickets of stems in the window.",
        writes="One estimate_calibration journal signal.",
        lock="None; journal append takes journal.lock.",
        exits="0 when recorded; 2 on refusal.",
        examples=["clutch engine calibrate"],
    )
    # Replace argparse's flat choice listing with one ordered command listing.
    sub.help = argparse.SUPPRESS
    lines = ["Commands:"]
    for action in sub._choices_actions:
        lines.append(f"  {action.dest}  {action.help}")
        child = _subparsers(sub.choices[action.dest])
        if child:
            lines.extend(f"  {action.dest} {item.dest}  {item.help}" for item in child._choices_actions)
    ap.epilog = "\n".join(lines) + "\n\nRun clutch help <command> for command help."
    ap.formatter_class = argparse.RawDescriptionHelpFormatter
    return ap


def _run_context_suggest(config, root, stem, *, fs, env=None, connect=duckdb.connect, require=False):
    try:
        files, chunks = context.suggest_for_stem(index.index_dir(root, env=env), root, stem, fs=fs, connect=connect)
    except runner.Refusal as exc:
        return _fail("context suggest", str(exc))
    lines = files + chunks
    print("context suggest: suggested" if lines else "context suggest: none")
    for selector, reason in lines:
        print(f"- {selector}  # {reason}")
    return 1 if require and not lines else 0


async def _run_index_query(config, root, text, *, fs, exec_, env, creator, limit=10, query=index.query):
    result = await query(config, root, text, fs=fs, exec_=exec_, env=child_env(env, config, serving=None), creator=creator, limit=limit)
    if result.outcome in ("found", "no_match"):
        print("index query: found" if result.hits else "index query: none")
        for hit in result.hits:
            details = [f"[{hit.kind}]" if hit.kind else "", hit.purpose, f"owner: {hit.owner}" if hit.owner else "", f"relates: {', '.join(hit.relates)}" if hit.relates else ""]
            print(f"- {hit.selector}  # {', '.join(part for part in details if part)}")
        return 0
    remedies = {
        "invalid_input": "provide non-blank text and a limit from 1 to 50",
        "no_index": "run clutch index build",
        "index_unreadable": "retry after refresh or run clutch index build",
        "fulltext_unavailable": "run clutch index build with full-text search available",
    }
    message = result.findings[-1] if result.findings else result.outcome
    return _fail("index query", f"{message} -- {remedies[result.outcome]}")


async def _run_index(config, root, *, fs, git, exec_, env, store, creator, build=index.build):
    try:
        findings = await build(config, root, fs=fs, git=git, exec_=exec_, env=child_env(env, config, serving=None), store=store, creator=creator)
    except Exception as exc:
        return _fail("index build", f"build raised {type(exc).__name__}: {exc} -- resolve the error and retry clutch index build")
    exits = [INDEX_FINDING_EXITS.get(f.partition(": ")[0], 2) if ": " in f else 2 for f in findings]
    if 2 in exits:
        finding = next(f for f, code in zip(findings, exits) if code == 2)
        return _fail("index build", f"{finding} -- resolve the finding and retry clutch index build")
    if findings:
        print("index build: built_with_findings")
        for finding in findings:
            print(finding)
        return 1
    print("index build: built")
    return 0


async def _run_meta(verb, config, root, fs, tracked, sha, paths=(), ask=None):
    from clutch import meta

    missing = [path for path in paths if not any(meta._files(config, tracked, (path,)))]
    if missing:
        for path in missing:
            _fail(f"meta {verb}", f"{path}: selects no tracked file -- for a new file, run git add -N {path} then rerun; otherwise name a .md or .py path under a configured meta.paths root")
        return 2

    if verb == "refresh":
        changed, malformed = meta.refresh(config, root, fs, tracked, sha, paths)
        for path in changed:
            print(path)
        for path in malformed:
            _fail("meta refresh", f"{path}: malformed -- fix or remove the block so it has schema plus the six keys with a valid kind, then rerun clutch meta refresh")
        return 2 if malformed else 0
    if verb == "fill":
        from clutch import metafill
        from clutch.runner import SPECS_DIR
        from clutch.specs import load_spec

        spec = load_spec((SPECS_DIR / "meta.md").read_text())
        changed, rejected = await metafill.fill(config, root, fs, tracked, sha, spec, ask, paths)
        for path in changed:
            print(path)
        for path, reason in rejected:
            _fail("meta fill", f"{path}: {reason}")
        return 2 if any(reason in ("malformed", "infra_error", "timeout", "render_over_bound") for _, reason in rejected) else 1 if rejected else 0
    findings = meta.check(config, root, fs, tracked, sha, paths)
    for path, reason in findings:
        print(f"{path}: {reason}")
    return 1 if findings else 0


def main(
    argv: Sequence[str] | None = None,
    *,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
    clock: Clock = _clock,
    pipeline: runner.Pipeline = runner.pipeline,
    reexec: ProcessExec | None = None,
    spawn: Callable = seams.spawn_detached,
    service_client=None,
    service_runner=StateService.run,
    exec_: ProcessExec | None = None,
    terminal: tuple[Callable[[], bool], Callable[[str], str]] | None = None,
) -> int:
    invocation = list(argv) if argv is not None else sys.argv[1:]
    parser = _parser()
    if invocation and invocation[0] in ("--help", "-h"):
        invocation = ["help", *invocation[1:]]
    args = parser.parse_args(invocation)
    if args.verb == "doc" and args.doc_verb == "derive":
        if args.stale and any(v is not None for v in (args.type, args.audience, args.out)):
            return _fail("doc derive", "Use --stale without --type, --audience or --out")
        if not args.stale and not (args.type and args.audience):
            return _fail("doc derive", "Supply --type and --audience or use --stale")
    if args.verb == "doc" and args.doc_verb == "apply":
        if args.patch and not args.accept:
            return _fail("doc apply", "Use --patch only with --accept")
        if args.accept or args.reject:
            from clutch.docs_agent.fold import DocFoldError, accept_proposal, reject_proposal

            repo = Path(cwd) if cwd is not None else Path.cwd()
            try:
                if args.accept:
                    result = accept_proposal(repo / args.target, patch_path=repo / args.patch if args.patch else None)
                    message = f"accepted {result.canonical_path}"
                else:
                    result = reject_proposal(repo / args.target)
                    message = f"rejected {result.proposal_path}"
            except DocFoldError as exc:
                return _fail("doc apply", str(exc))
            print(result.model_dump_json() if args.json else f"doc apply: {message}")
            return 0
    if args.verb == "doc" and args.doc_verb in ("facets", "render", "status"):
        if args.doc_verb == "render":
            from clutch.docs_agent.render import RenderError, render_document
            from clutch.workspace import load_workspace

            repo = Path(cwd) if cwd is not None else Path.cwd()
            env = dict(os.environ) if env is None else env
            workspace = args.workspace or default_workspace_dir(env)
            documents = None
            try:
                if workspace:
                    workspace = repo / workspace
                    if args.workspace or (workspace / "workspace.yaml").exists():
                        documents = load_workspace(workspace).documents
                result = asyncio.run(
                    render_document(
                        repo / args.input,
                        fmt=args.format,
                        theme=args.theme,
                        output_path=repo / args.out if args.out else None,
                        documents=documents,
                        workspace_dir=workspace,
                        exec_=exec_,
                        cwd=repo,
                        env={key: env[key] for key in ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT") if key in env},
                    )
                )
            except WorkspaceError as exc:
                return _fail("doc render", f"{exc}. Check --workspace and workspace.yaml.")
            except RenderError as exc:
                return _fail("doc render", str(exc))
            if args.json:
                print(json.dumps(result))
            elif "content" in result:
                sys.stdout.write(result["content"])
            else:
                print(f"doc render: {result['output']}")
            return 0

        if args.doc_verb == "status":
            from clutch.docs_agent.docset import DocsetError, status_report

            repo = (cwd or Path.cwd()).resolve()
            workspace = args.workspace or default_workspace_dir(env)
            try:
                report = status_report(cwd=repo, paths=args.paths, workspace_dir=repo / workspace if workspace else None, project=args.project)
            except (DocsetError, WorkspaceError) as exc:
                return _fail("doc status", f"{exc}. Check the selected paths and workspace registration.")
            if args.json:
                print(json.dumps(report))
            elif not report["docsets"]:
                print("doc status: none")
            else:
                for item in report["docsets"]:
                    prefix = f"{item['scope']}: " if item["scope"] else ""
                    print(f"{prefix}{item['docset_dir']}/{item['canonical']['path']}")
                    for row in item["derived"] + item["render_artifacts"]:
                        print(f"  {row['path']}: {row['state']}")
            return 0

        from clutch.docs_agent.facets import FacetError, list_facets

        try:
            listing = list_facets(dimension=args.dimension, trigger=args.trigger)
        except FacetError as exc:
            return _fail("doc facets", str(exc))
        if args.json:
            print(json.dumps(listing))
        else:
            print("Triggers")
            for key, summary in listing["triggers"].items():
                print(f"  {key}: {summary}")
            for dimension, entries in listing["facets"].items():
                print(dimension)
                for tag, summary in entries.items():
                    print(f"  {dimension}/{tag}: {summary}")
        return 0
    if args.verb == "help":
        target = parser
        for word in args.command:
            children = _subparsers(target)
            if children is None or word not in children.choices:
                return _fail("help", f"unknown command {' '.join(args.command)} -- run clutch help to list commands")
            target = children.choices[word]
        target.print_help()
        return 0
    repo = Path(cwd) if cwd is not None else Path.cwd()
    env = dict(os.environ) if env is None else env

    engine_workspace = None
    if args.verb == "engine" and args.engine_verb == "serve":
        engine_workspace = args.workspace
        if engine_workspace is None and args.config is None and not (repo / "config.yaml").exists():
            engine_workspace = default_workspace_dir(env)
    if engine_workspace or (args.verb == "service" and args.service_verb == "serve"):
        try:
            directory = engine_workspace or args.workspace or default_workspace_dir(env)
            workspace = (repo / directory).resolve() if directory else None
            if engine_workspace and args.detach:
                client = service_client or ServiceClient(default_socket_path(env), db_path=default_db_path(env), spawn=spawn)
                print(json.dumps(asyncio.run(client.call("serve.start", {"workspace_dir": str(workspace)}, ensure_started=True))))
            else:
                service = StateService(
                    default_db_path(env),
                    default_socket_path(env),
                    workspace_dir=workspace,
                    http_addr=None if engine_workspace else args.http,
                    serve_active=bool(engine_workspace) or args.serve,
                    env=env,
                )
                asyncio.run(service_runner(service))
        except (ValueError, ServiceError, WorkspaceError, OSError) as exc:
            return _fail(f"{args.verb} serve", str(exc))
        except KeyboardInterrupt:
            pass
        return 0

    if args.verb in {"service", "project", "self"} or (args.verb == "roadmap" and args.roadmap_verb == "fold"):
        if service_client is None:
            service_client = ServiceClient(default_socket_path(env), db_path=default_db_path(env), spawn=spawn)
        if args.verb == "roadmap":
            try:
                workspace = args.workspace or default_workspace_dir(env)
                params = dict(paths=[str((repo / p).resolve()) for p in args.paths], workspace=str((repo / workspace).resolve()) if workspace else None, milestone=args.milestone, dry_run=args.dry_run)
                print(json.dumps(asyncio.run(service_client.call("roadmap.fold", params))))
                return 0
            except (ServiceError, WorkspaceError, OSError) as exc:
                return _fail("roadmap fold", str(exc))
        if args.verb == "self":
            try:
                result = asyncio.run(
                    upgrade_self(source=args.source, service_client=service_client, exec_=exec_ or SubprocessExec(), env=env, socket_path=service_client.socket_path, cwd=repo, clock=clock)
                )
            except (ServiceError, OSError, ExecutableNotFound) as exc:
                return _fail("self upgrade", str(exc))
            print(json.dumps(result))
            return 0
        subverb = args.service_verb if args.verb == "service" else args.project_verb
        try:
            print(json.dumps(asyncio.run(_service_command(service_client, args, subverb, env))))
        except ServiceUnavailable as exc:
            if subverb != "stop":
                return _fail(f"{args.verb} {subverb}", str(exc))
            print("service not running")
        except (ServiceError, WorkspaceError, OSError) as exc:
            return _fail(f"{args.verb} {subverb}", str(exc))
        return 0

    if args.verb == "mcp":
        from clutch import mcp

        if args.mcp_verb == "hook-repo":
            print(json.dumps(mcp.record_active_repo_from_hook(sys.stdin, env=env)))
            return 0
        try:
            if args.check:
                mcp.check_server(mcp.ClutchMCPServer(default_cwd=repo, config_path=args.config, env=env, clock=clock, spawn=spawn, service_client=service_client))
                print("MCP dashboard and tools verified")
                return 0
            mcp.serve_stdio(default_cwd=repo, config_path=args.config, env=env, clock=clock, spawn=spawn, service_client=service_client)
        except runner.Refusal as exc:
            return _fail("mcp serve", f"{exc.code}: {exc}")
        except KeyboardInterrupt:
            pass
        return 0

    # Utilities
    def handle_docs():
        for name, purpose in (
            ("authoring", "ticket authoring"),
            ("running", "host operation"),
            ("contract", "host contract"),
            ("qwen", "local qwen provider setup"),
            ("antigravity", "antigravity provider setup"),
            ("training", "training data export and evaluation"),
        ):
            print(f"{Path(clutch.__file__).parent / 'docs' / f'host-{name}.md'}  {purpose}")
        return 0

    def handle_init_config():
        async def init_config():
            exec_ = SubprocessExec()
            statuses = [await cli_status(name, exec_=exec_, env=env, cwd=repo) for name in ADAPTERS]
            listings = {status.name: await ADAPTERS[status.name].list_models(exec_=exec_, env=env, cwd=repo) for status in statuses if status.where != "absent"}
            try:
                return suggest_config(statuses, listings)
            except ValueError:
                raise runner.Refusal("no provider CLI found", f"run: clutch provider install {'|'.join(name for name in sorted(ADAPTERS) if ADAPTERS[name].PACKAGE is not None)}") from None

        text = asyncio.run(init_config())
        load_config_text(text, path=repo / "config.yaml", cwd=repo)
        print(text, end="")
        if args.write:
            try:
                LocalFileSystem().publish(repo / "config.yaml", text.encode())
            except FileExistsError:
                raise runner.Refusal("config.yaml already exists", "remove it, or omit --write and merge the printed suggestion by hand") from None
        return 0

    def handle_install():
        for name in args.providers:
            if name not in ADAPTERS:
                raise runner.Refusal(f"unknown provider {name!r}", f"name one of {', '.join(sorted(ADAPTERS))}")

        for name in args.providers:
            if ADAPTERS[name].PACKAGE is None:
                raise runner.Refusal(f"{name} is not installed through pnpm", f"follow clutch/docs/host-{name}.md")

        async def install():
            exec_ = SubprocessExec()
            for name in args.providers or ADAPTERS:
                if args.providers:
                    package = ADAPTERS[name].PACKAGE
                    try:
                        rc, _, err = await exec_.run(["pnpm", "add", "-D", f"--allow-build={package}", f"{package}@latest"], cwd=repo, env=tool_env(env, repo), timeout=INSTALL_TIMEOUT_S)
                    except ExecutableNotFound:
                        raise runner.Refusal("pnpm is not on PATH", "install pnpm (https://pnpm.io/installation), then rerun clutch provider install") from None
                    if rc:
                        lines = [line for line in err.splitlines() if line.strip()]
                        raise runner.Refusal(f"pnpm add {package}@latest failed (rc {rc}): {lines[-1] if lines else ''}", "fix the pnpm error, then rerun clutch provider install")
                status = await cli_status(name, exec_=exec_, env=env, cwd=repo)
                if args.providers and status.version is None:
                    raise runner.Refusal(f"{name} CLI printed no version after install", f"rerun clutch provider install {name}; if this repeats, check that pnpm allowed the package's build script")
                if status.package is None:
                    print(
                        f"{status.name}: {status.where}{' ' + status.version if status.version else ''}, installed outside pnpm"
                        + (f" -- follow clutch/docs/host-{name}.md" if status.where == "absent" else "")
                    )
                    continue
                print(
                    f"{status.name}: {status.where}{' ' + status.version if status.version else ''}, package {status.package}"
                    + (f" -- run: clutch provider install {name}" if status.where == "absent" else "")
                )
                if name == "qwen":
                    print("ollama: not installed by clutch; follow clutch/docs/host-qwen.md")

        asyncio.run(install())
        return 0

    def handle_migrate_config():
        migrate_config(args.config, cwd=repo, fs=LocalFileSystem())
        return 0

    def handle_covgate():
        from clutch.covgate import run_gate

        if len(args.command) < 2 or args.command[0] != "--":
            return _fail(args.verb, "name the unit-test command after --")
        command = args.command[1:]
        # ProcessExec starts a new session, orphaning the test run when Check kills
        # coverage gate's group on timeout; inheriting the group carries the kill to it.
        try:
            return run_gate(command, gate_path=repo / args.gate, report_path=repo / args.report, run=lambda argv: subprocess.run(argv, cwd=repo, env=env).returncode)
        except FileNotFoundError:
            return _fail(args.verb, f"{command[0]} not found -- install it or correct the command after --")

    def handle_antigravity():
        if args.workspace and args.verify:
            raise runner.Refusal("--workspace and --verify cannot be combined", "verify a plugin installation instead")
        if args.workspace and args.plugin_dir is not None:
            raise runner.Refusal("--workspace and --plugin-dir cannot be combined", "choose one installation target")
        if args.workspace:
            paths = antigravity.install_workspace_skills(repo=repo, fs=LocalFileSystem())
        else:
            target = args.plugin_dir or antigravity.default_plugin_dir(env)
            if target is None:
                raise runner.Refusal("HOME is missing or blank", "set HOME or use --plugin-dir PATH")
            fs = LocalFileSystem()
            paths = antigravity.install_plugin(plugin_dir=target, fs=fs, path=env.get("PATH"))
            if args.verify:
                findings = antigravity.verify_plugin(target, fs=fs)
                if findings:
                    raise runner.Refusal("; ".join(findings), "repair the plugin installation")
        for path in paths:
            print(path)
        if not args.workspace:
            print("Toggle [ClutchWork](customization://clutchwork) to refresh the MCP server.")
        return 0

    def handle_doctor():
        from clutch import doctor

        results = asyncio.run(doctor.check(repo=repo, config_path=args.config, env=env, exec_=SubprocessExec(), clock=clock, sleep=asyncio.sleep, in_venv=sys.prefix != sys.base_prefix))
        print(doctor.render(results), end="")
        return 0 if all(r.passed for r in results) else 2

    def handle_issue():
        try:
            body = (repo / args.body).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise runner.Refusal(f"cannot read --body file {args.body}: {exc}", "pass the path of a UTF-8 Markdown file") from None
        try:
            redactor = Redactor.from_config(load_config(args.config, cwd=repo), env)
        except ConfigError as exc:
            print(f"issue: config did not load, so no secrets were scrubbed: {exc}", file=sys.stderr)
            redactor = Redactor({})
        print(issue.link(args.issue_class, args.title, body, redactor.scrub))
        return 0

    def handle_update_config():
        async def update_config():
            suggested = False
            exec_ = SubprocessExec()
            for provider in config.providers:
                name = provider.name
                if name not in ADAPTERS:
                    print(f"{name}: no shipped cli adapter; name one of {', '.join(sorted(ADAPTERS))}")
                    suggested = True
                    continue
                try:
                    listing = await ADAPTERS[name].list_models(exec_=exec_, env=child_env(env, config, provider), cwd=repo)
                except ExecutableNotFound as exc:
                    raise runner.Refusal(str(exc), f"follow clutch/docs/host-{name}.md" if ADAPTERS[name].PACKAGE is None else f"run: clutch provider install {name}") from None
                print(name)
                served = " ".join(f"{label}={model}" if label != model else model for label, model in listing.models.items())
                print(f"  serves: {served or 'nothing listed'}")
                for problem in listing.problems:
                    print(f"  problem: {problem}")
                configured = [(f"models_by_tier.{tier}", getattr(provider.models_by_tier, tier)) for tier in TIERS]
                configured += [
                    (f"routing[{i}].candidates[{j}].model", candidate.model)
                    for i, route in enumerate(config.routing)
                    for j, candidate in enumerate(route.candidates)
                    if candidate.provider == name and candidate.model is not None
                ]
                for where, model in configured:
                    alias = next((label for label, value in listing.models.items() if label != value and label in model), None)
                    if model in listing.models.values():
                        status = "current"
                    elif alias:
                        status = f"-> {listing.models[alias]} (latest {alias})"
                    elif model == PLACEHOLDER:
                        status = "is the placeholder; pick a served name"
                    elif not listing.models and listing.problems:
                        status = "unverified; no models listed (see problem above)"
                    else:
                        status = "not served; pick a served name"
                    print(f"  {where}: {model} {status}")
                    suggested |= status != "current"
            return int(suggested)

        return asyncio.run(update_config())

    def handle_probe():
        declared = {p.name: p for p in config.providers}
        unknown = set(args.providers) - declared.keys()
        if unknown:
            print(f"unknown providers: {', '.join(sorted(unknown))}; declared providers: {', '.join(declared)}", file=sys.stderr)
            return 2

        async def probe():
            failed = False
            exec_ = SubprocessExec()
            redactor = Redactor.from_config(config, env)
            for name in args.providers or declared:
                provider = declared[name]
                try:
                    if name not in ADAPTERS:
                        raise ProviderSetupError(f"provider {name!r} has no shipped cli adapter; name a provider one of {sorted(ADAPTERS)}")
                    adapter = ADAPTERS[name](
                        provider,
                        config=config,
                        exec_=exec_,
                        fs=LocalFileSystem(),
                        redactor=redactor,
                        env=env,
                        cwd=repo,
                        timeout=PREFLIGHT_TIMEOUT_S,
                    )
                except Exception as exc:
                    print(f"{name}: {exc}")
                    failed = True
                    continue
                seen = set()
                for tier in TIERS:
                    model = getattr(provider.models_by_tier, tier)
                    if model in seen:
                        continue
                    seen.add(model)
                    req = LLMRequest(surface="preflight", rendered=PROBE_PROMPT, tier=tier, effort="low", subject=model, worktree=None)
                    try:
                        await adapter.invoke(req, model)
                        print(f"{name} {model}: ok")
                    except Exception as exc:
                        road = getattr(exc, "paved_road", None)
                        print(f"{name} {model}: {exc}" + (f" -- {road}" if road else ""))
                        failed = True
            return 1 if failed else 0

        return asyncio.run(probe())

    def handle_covmap():
        from clutch.covmap import build

        asyncio.run(build(repo=repo, config=config, exec_=exec_, git=checkout.git, fs=checkout.fs, env=child_env(env, config)))
        return 0

    # Projections
    def handle_watch():
        from clutch import observe

        context = _observe_context(repo, config, args.config, exec_, checkout.git, env)
        if args.view_verb == "snapshot":
            print(
                json.dumps(
                    observe.snapshot(
                        context,
                        merged_limit=_limit_value(args.merged_limit, config.snapshot_merged_limit),
                        resolved_box_limit=_limit_value(args.resolved_box_limit, config.snapshot_resolved_box_limit),
                        steps_limit=_limit_value(args.steps_limit, config.snapshot_steps_limit),
                    )
                )
            )
        elif args.once:
            print(observe.text_snapshot(context))
        else:
            try:
                while True:
                    print("\033[2J\033[H" + observe.text_snapshot(context), flush=True)
                    time.sleep(3)
            except KeyboardInterrupt:
                pass
        return 0

    def handle_events():
        from clutch import events

        if not args.once and (args.cursor is not None or args.timeout is not None):
            raise runner.Refusal("--cursor and --timeout require --once", "use clutch view events --once")
        try:
            if args.once:
                try:
                    cursor, lines, timed_out = events.wait_once(config.state_dir, cursor=args.cursor, timeout=300.0 if args.timeout is None else args.timeout, sleep=time.sleep, clock=time.monotonic)
                except ValueError as exc:
                    raise runner.Refusal(str(exc), "provide a valid cursor and nonnegative finite timeout") from exc
                print(json.dumps({"cursor": cursor, "events": lines, "timed_out": timed_out}))
            else:
                events.stream(config.state_dir, sleep=time.sleep, write=lambda line: print(line, flush=True))
        except KeyboardInterrupt:
            pass
        return 0

    def handle_stats():
        from clutch.stats import parse_split, project_split, render_stats, stats_tree, window_start

        events = checkout.journal.read()
        now = checkout.clock()
        try:
            if args.split is not None:
                split = parse_split(args.split)
            else:
                window_start(events, now, args.window)
        except ValueError as exc:
            return _fail(args.verb, str(exc))
        result = project_split(events, now=now, split=split) if args.split is not None else asyncio.run(_stats(checkout, events, now, args.window))
        print(json.dumps(stats_tree(result) if args.tree else result) if args.tree or args.json else render_stats(result), end="\n" if args.tree or args.json else "")
        return 0

    def handle_calibrate():
        from clutch.calibration import calibrate, render

        print(render(calibrate(checkout.journal, checkout.fs, repo, config.calibration.every)), end="")
        return 0

    def handle_status():
        from clutch.evidence.store import EvidenceStore, size_warning

        projection = asyncio.run(_status(checkout))
        print(render(projection, short=args.short, resolved_box_limit=_limit_value(args.resolved_box_limit, 20)), end="")
        fs = checkout.fs
        store = EvidenceStore(config.state_dir, fs, fs.read_bytes, fs.size, lambda text: text)
        if message := size_warning(store, config.evidence.warn_gb):
            print(f"evidence: {message}")
        return 0

    # Authoring
    def handle_new():
        return _new(repo, args.stem, args.kind, args.evidence or (), args.reference or (), args.input or ())

    def handle_prompt():
        def running_stems():
            last = observe.last_bodies(observe.as_events(observe.journal(config.state_dir)))
            return observe.running_stems(config.state_dir, last)

        def draft_stems():
            exec_ = SubprocessExec()
            git = Git(exec_, env={**child_env(env, config), "GIT_OPTIONAL_LOCKS": "0"}, timeout=GIT_TIMEOUT_S)
            ctx = _observe_context(repo, config, args.config, exec_, git, env)
            return [row["stem"] for row in observe.snapshot(ctx)["rows"] if row["draft"]]

        result, catalog = ask.resolve_prompt(args.kind, getattr(args, "stems", ()), name=getattr(args, "name", None), config=config, repo=repo, running_stems=running_stems, draft_stems=draft_stems)
        if catalog is not None:
            for entry in catalog["entries"]:
                print(f"{' '.join(entry['argv'])}\t{entry['takes']}\t{entry['description']}")
            for path, message in catalog["problems"]:
                print(f"{path}: {message}", file=sys.stderr)
            return 2 if catalog["problems"] else 0
        print(result, end="")
        return 0

    def handle_suggest():
        from clutch.box import BoxError, suggest_with_dedup

        if args.threshold is not None and not 0 <= args.threshold <= 1:
            raise runner.Refusal("invalid --threshold", "choose a value from 0 to 1")
        try:
            outcome = asyncio.run(
                suggest_with_dedup(
                    config.state_dir,
                    checkout.fs,
                    checkout.journal,
                    args.summary,
                    occurrence_id=uuid4().hex,
                    config=config,
                    root=repo,
                    exec_=exec_,
                    env=child_env(env, config, serving=None),
                    threshold=args.threshold,
                    duplicate_of=args.duplicate_of,
                    force=args.force,
                )
            )
        except BoxError as exc:
            raise runner.Refusal(str(exc), "select a pending id from clutch view status") from exc
        if outcome.action == "candidates":
            print(f"suggest: near-duplicates found ({outcome.mode})")
            for hit in outcome.hits:
                print(f"- {hit.ref} (score {hit.score:.3f}): {hit.text.splitlines()[0]}")
            print("re-run with --duplicate-of <box_id> to count as a duplicate, or --force to file anyway")
        elif outcome.action == "deduplicated":
            print(f"suggest: counted as duplicate of {outcome.id} (count {outcome.duplicate_count})")
        else:
            print(f"suggest: filed {outcome.id}" if outcome.created else f"suggest: already in the box as {outcome.id}")
        return 0

    def handle_lint():
        return asyncio.run(_lint(checkout, args.stems))

    def handle_order():
        return _order(checkout, args.stem, args.priority, args.runs_before)

    def handle_review():
        for stem in args.stems:
            if result := asyncio.run(_review(checkout, stem)):
                return result
        return 0

    # Control
    def handle_control():
        return asyncio.run(_control(checkout, args.engine_verb))

    def handle_verdict():
        for stem in args.stems:
            if result := asyncio.run(_verdict(checkout, stem, args.ticket_verb, read_input, args.yes, args.extension, reason=getattr(args, "reason", None))):
                return result
        return 0

    # Lock holders
    def handle_index():
        if args.index_verb == "query":
            return asyncio.run(_run_index_query(config, repo, args.text, fs=checkout.fs, exec_=exec_, env=env, creator=index.default_creator, limit=args.limit))

        from clutch.evidence.store import EvidenceStore

        async def run():
            async with _locked(config.state_dir, "index build", instance_id=await checkout.git.describe(repo), clock=clock):
                redactor = Redactor.from_config(config, env)
                store = EvidenceStore(config.state_dir, checkout.fs, checkout.fs.read_bytes, checkout.fs.size, redactor.scrub)
                return await _run_index(config, repo, fs=checkout.fs, git=checkout.git, exec_=exec_, env=env, store=store, creator=index.default_creator)

        return asyncio.run(run())

    def handle_meta():
        async def run():
            async def execute():
                files = await checkout.git.ls_files(repo)
                sha = await checkout.git.rev_parse(repo, "HEAD")
                if args.meta_verb == "fill":
                    from clutch import metafill
                    from clutch.driver import Driver
                    from clutch.runner import SPECS_DIR
                    from clutch.specs import load_spec

                    session = build_control(checkout).providers
                    try:
                        llm = await _preflighted_llm(checkout, session)
                        driver = Driver.from_config(config, journal=checkout.journal, llm=llm, env=env, clock=clock, sleep=checkout.sleep, fs=checkout.fs)
                        spec = load_spec((SPECS_DIR / "meta.md").read_text())
                        ask = metafill.make_ask(driver, spec, repo, len(checkout.journal.read()))
                        return await _run_meta(args.meta_verb, config, repo, checkout.fs, files, sha, args.paths, ask)
                    finally:
                        await session.close()
                return await _run_meta(args.meta_verb, config, repo, checkout.fs, files, sha, args.paths)

            if args.meta_verb == "fill":
                async with _locked(config.state_dir, f"meta {args.meta_verb}", instance_id=await checkout.git.describe(repo), clock=clock):
                    return await execute()
            return await execute()

        return asyncio.run(run())

    def handle_roadmap():
        from clutch import roadmap

        if args.roadmap_verb == "status":
            print("\n".join(asyncio.run(roadmap.status(checkout))))
            return 0
        if args.roadmap_verb == "merged":
            ok, lines = asyncio.run(
                roadmap.merged(
                    checkout,
                    args.stems,
                    release=args.release,
                    priorities=args.priority or (),
                    since=args.since,
                    at_least=args.at_least,
                    source=args.source,
                    unattended=args.unattended,
                    parallel=args.parallel,
                )
            )
            print("\n".join(lines))
            return 0 if ok else 1
        ahead = config.roadmap.ahead if args.ahead is None else args.ahead
        if ahead < 1:
            raise runner.Refusal("--ahead must be at least 1", "choose a positive window")

        async def roadmap_pass():
            async with _locked(config.state_dir, "roadmap", instance_id=await checkout.git.describe(repo), clock=clock):
                await runner.reap(checkout)
                session = build_control(checkout).providers
                try:

                    async def author_messages(ids):
                        llm = await _preflighted_llm(checkout, session)
                        await triage.triage_pass(checkout, llm, frozenset(ids))

                    return await roadmap.author_ahead(checkout, ahead, author_messages)
                finally:
                    await session.close()

        print("\n".join(asyncio.run(roadmap_pass())))
        return 0

    def handle_release():
        from clutch import release

        async def release_version():
            async with _locked(config.state_dir, "release", instance_id=await checkout.git.describe(repo), clock=clock):
                version, sha = await release.release(repo, checkout.git, checkout.exec_, checkout.fs, child_env(env, config), args.part, checkout.clock().date().isoformat())
                release.journal_release(checkout.journal, version, sha)
                return version, sha

        version, sha = asyncio.run(release_version())
        print(f"release: tagged v{version} at {sha}")
        return 0

    def handle_publish():
        from clutch import release

        async def publish_version():
            async with _locked(config.state_dir, "publish", instance_id=await checkout.git.describe(repo), clock=clock):
                return await release.publish(repo, checkout.git, checkout.exec_, checkout.fs, env, config)

        version, artifacts, uploaded = asyncio.run(publish_version())
        for artifact in artifacts:
            print(f"publish: built {artifact}")
        print(f"publish: uploaded {version} to PyPI" if uploaded else "publish: release.publish is false; uploaded nothing -- set release.publish: true in config.yaml to upload")
        return 0

    def handle_ship():
        from clutch import release

        async def ship_release():
            async with _locked(config.state_dir, "release ship", instance_id=await checkout.git.describe(repo), clock=clock):
                async with checkout.git.main_write():
                    if config.release.publish:
                        await release.publishable(repo, checkout.git, env, config)
                    version, sha = await release.release(repo, checkout.git, checkout.exec_, checkout.fs, child_env(env, config), "minor", checkout.clock().date().isoformat())
                    release.journal_release(checkout.journal, version, sha)
                    lines = [f"release: tagged v{version} at {sha}"]
                    if config.release.publish:
                        version, _, _ = await release.publish(repo, checkout.git, checkout.exec_, checkout.fs, env, config)
                        lines.append(f"publish: uploaded {version} to PyPI")
                    lines.extend(await release.run_packages(repo, checkout.exec_, checkout.fs, env, config))
                    return lines

        lines = asyncio.run(ship_release())
        print("\n".join(lines))
        return 0

    def handle_dismiss():
        print("\n".join(asyncio.run(runner.dismiss_boxes(checkout, args.ids, lock_ctx_factory=_locked, reap_fn=runner.reap, dismiss_fn=triage.dismiss))))
        return 0

    def handle_triage():
        result = asyncio.run(
            runner.triage_or_submit(checkout, args.ids, lock_ctx_factory=_locked, build_control_fn=build_control, preflighted_llm_fn=_preflighted_llm, submit_fn=_submit_engine, reap_fn=runner.reap)
        )
        if result["submitted"]:
            print(f"triage submitted: {result['request_id']}")
        else:
            lines = result["lines"]
            print("\n".join(line for _, line in lines) if lines else "no pending suggestions")
        return 0

    def handle_serve():
        return asyncio.run(serve.serve(checkout, config_path=args.config, signals=_engine_signals, argv=invocation, reexec=reexec or SubprocessExec()))

    def handle_retro():
        return asyncio.run(_retro(checkout, pipeline, config_path=args.config))

    def handle_detach():
        verb = args.engine_verb
        pid, output = serve.start_detached(repo, config.state_dir, verb, config_path=args.config, env=env, spawn=spawn)
        print(f"{verb}: pid {pid}, output {output}")
        return 0

    def handle_pipeline():
        nonlocal checkout
        checkout = replace(checkout, control=build_control(checkout))
        checkout.control.load_config = _config_reloader(args.config, repo)
        dispatch = pipeline(checkout)
        if args.verb == "engine" and args.engine_verb == "drain":
            from clutch.retro import Retro

            class DrainDispatch:
                _retro = Retro(checkout, dispatch)

                async def __call__(self, ticket):
                    return await dispatch(ticket)

                def __getattr__(self, name):
                    return getattr(dispatch, name)

            # The handoff uses its own process seam.
            report = asyncio.run(
                drain.drain(
                    checkout,
                    DrainDispatch(),
                    signals=_engine_signals,
                    reexec=reexec or SubprocessExec(),
                    parked=args.parked,
                    deadline=args.deadline,
                    stop_lifecycle=args.stop_lifecycle,
                    argv=(["--config", str(args.config)] if args.config else []) + ["engine", "drain"],
                )
            )
            if report.handoff is None:
                print(report.render(), end="")
            return report.exit_code
        return asyncio.run(runner.run_ticket(args.stem, checkout, dispatch))

    def handle_evidence():
        from compression.zstd import ZstdError

        from clutch.evidence import views
        from clutch.evidence.schema import json_schema
        from clutch.evidence.store import SKIP, CaptureNotFound, CaptureUnreadable, EvidenceStore

        if args.evidence_verb == "schema":
            print(json.dumps(json_schema(args.record), indent=2))
            return 0
        redactor = Redactor.from_config(config, env)
        store = EvidenceStore(config.state_dir, checkout.fs, checkout.fs.read_bytes, checkout.fs.size, redactor.scrub)
        if args.evidence_verb == "prune":
            if args.to_gb < 0:
                raise runner.Refusal("negative evidence target", "supply a nonnegative --to-gb N")

            async def prune_evidence():
                async with _locked(config.state_dir, "evidence prune", instance_id=await checkout.git.describe(repo), clock=clock):
                    before = store.blob_bytes()
                    store.prune(args.to_gb * 10**9)
                    print(f"evidence blobs: {before} bytes before, {store.blob_bytes()} bytes after")

            asyncio.run(prune_evidence())
            return 0
        if args.evidence_verb == "captures":
            road = f"list what exists with clutch evidence captures {args.stem}"
            if args.name is not None and args.attempt is None:
                raise runner.Refusal("capture name requires an attempt", road)
            try:
                if args.name is not None:
                    print(store.get_capture(args.stem, args.attempt, args.name).decode("utf-8", errors="replace"), end="")
                else:
                    pairs = store.captures(args.stem, args.attempt)
                    print("\n".join(f"{attempt} {name}" for attempt, name in pairs) if pairs else f"no captures for {args.stem}")
                return 0
            except ValueError as exc:
                raise runner.Refusal(f"invalid capture input: {exc}", road) from None
            except CaptureNotFound:
                raise runner.Refusal("no capture for the requested attempt and name", road) from None
            except CaptureUnreadable, OSError:
                raise runner.Refusal("unreadable capture", road) from None
        try:
            if args.evidence_verb == "show":
                start = store.read_record(args.call_key, "start")
                try:
                    end = store.read_record(args.call_key, "end")
                except FileNotFoundError:
                    end = None
                normalized, _ = store.read_normalized(args.call_key)
                print("\n".join(views.show_lines(start, end, normalized)))
                return 0
            skipped = 0
            normalized = 0
            records = []
            for key in store.call_keys(args.prefix if args.evidence_verb == "renormalize" else ""):
                start = store.read_record(key, "start")
                if args.evidence_verb == "coverage":
                    stored, unknown = store.read_normalized(key)
                    skipped += unknown
                    records.append((start, stored))
                    continue
                if start is SKIP or views.normalizer(start.provider.name) is None:
                    skipped += 1
                    continue
                try:
                    end = store.read_record(key, "end")
                    if end is SKIP:
                        skipped += 1
                        continue
                    times = json.loads(store.get_blob(end.raw.stdout_times))
                    stdout = store.get_blob(end.raw.stdout)
                except FileNotFoundError:
                    skipped += 1
                    continue
                view = views.build_view(start, stdout, times, store.put_blob)
                store.write_normalized(key, view["normalizer"], view)
                normalized += 1
            if args.evidence_verb == "renormalize":
                print(f"normalized: {normalized}, skipped: {skipped}")
            else:
                rows, skipped = views.coverage(records, skipped)
                for row in rows:
                    unknown = ", ".join(f"{name}: {count}" for name, count in row["unknown"]) or "none"
                    print(f"{row['provider']} {row['cli_version']}: {row['known_pct']:.1f}% known; unknown: {unknown}")
                print(f"skipped (unknown major version): {skipped}")
            return 0
        except (OSError, ValueError, KeyError, TypeError, IndexError, ZstdError) as exc:
            raise runner.Refusal(f"cannot read or normalize evidence: {exc}", "check the call key and evidence store permissions and records, then retry clutch evidence") from None

    def handle_backup():
        from clutch import backup, training
        from clutch.evidence.store import EvidenceStore

        action = args.backup_verb
        process = exec_ or SubprocessExec()
        allowed = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT", "DISPLAY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")
        tools = {key: env[key] for key in allowed if key in env}
        if action == "install":
            print(asyncio.run(backup.install_rclone(exec_=process, env=tools, cwd=repo)))
            return 0
        if action == "run":
            try:
                config.training_data.require_enabled()
            except ValueError as exc:
                raise BackupError("training data is off", str(exc)) from None
            settings = config.backup
            remote = settings.remote
            path = settings.rclone_config
        else:
            settings = load_config(args.config, cwd=repo).backup if (args.config or repo / "config.yaml").is_file() else Backup()
            remote = args.remote if args.remote is not None else settings.remote
            path = args.rclone_config or settings.rclone_config
        path = (repo / (path or backup.default_rclone_config(env)).expanduser()).resolve()
        if path.is_relative_to(repo.resolve()):
            raise BackupError("rclone config inside checkout", "choose a private path outside the checkout")
        client = Rclone(process, config_path=path, env=tools, cwd=repo)
        if action == "setup":
            if terminal is None and not sys.stdin.isatty():
                raise BackupError("interactive terminal required", "run clutch backup setup in a terminal")
            client_id = (terminal[1] if terminal else input)("OAuth client ID: ")
            secret = (terminal[1] if terminal else getpass.getpass)("OAuth client secret: ")
            result = asyncio.run(backup.setup_backup(client, remote_spec=remote, client_id=client_id, client_secret=secret, fs=LocalFileSystem()))
        elif action == "probe":
            result = asyncio.run(backup.probe_backup(client, remote_spec=remote))
        else:
            data_dir = args.data_dir if args.data_dir is not None else default_data_dir(env)
            fs = checkout.fs
            redactor = Redactor.from_config(config, env)
            store = EvidenceStore(data_dir, fs, fs.read_bytes, fs.size, redactor.scrub)
            result = asyncio.run(
                backup.run_backup(
                    store=store,
                    git=checkout.git,
                    repo=repo,
                    redactor=redactor,
                    config=config,
                    rclone=client,
                    fs=fs,
                    data_dir=data_dir,
                    clock=clock,
                    evidence=args.evidence,
                    dry_run=args.dry_run,
                    index=training.index_files(index.index_dir(repo, env=env), fs.size),
                    box_messages=Box(config.state_dir / BOX_DIR, fs).messages(),
                )
            )
        print(json.dumps(result))
        return 0

    def handle_training():
        from clutch import training
        from clutch.evidence.store import EvidenceStore

        try:
            config.training_data.require_enabled()
        except ValueError as e:
            raise runner.Refusal(f"training {args.training_verb} is off", str(e)) from None
        redactor = Redactor.from_config(config, env)
        store = EvidenceStore(config.state_dir, checkout.fs, checkout.fs.read_bytes, checkout.fs.size, redactor.scrub)
        if args.training_verb == "eval":
            try:
                only = set(checkout.fs.read_bytes(args.holdout).decode().splitlines())
            except (OSError, UnicodeError) as exc:
                raise runner.Refusal(f"cannot read holdout {args.holdout}: {exc}", "pass a readable UTF-8 holdout file from training export") from None

            tier, surface = args.route.split("/")
            ticket_states = training.ticket_states(default_db_path(env), checkout.fs.size, repo) if surface == "triage" else {}
            box_messages = Box(config.state_dir / BOX_DIR, checkout.fs).messages() if surface == "triage" else ()

            async def evaluation():
                files, _ = await training.render(
                    store, checkout.git, repo, redactor, config.training_data, checkout.fs.read_bytes, kinds=(surface,), only=only, box_messages=box_messages, ticket_states=ticket_states
                )
                session = build_control(checkout).providers
                try:
                    # Eval must not reconstruct or fire journal-backed timers.
                    llm = ProviderLLM(config, exec_=checkout.exec_, fs=checkout.fs, env=env, cwd=repo, timeout=runner.call_timeout(config), session=session)
                    problems = await llm.preflight()
                    if problems:
                        raise ProviderSetupError("; ".join(problems))
                    return await training.evaluate((json.loads(line) for line in files[f"{surface}.jsonl"].splitlines()), llm, tier, surface=surface)
                finally:
                    await session.close()

            counts = asyncio.run(evaluation())
            print(training.report_eval(counts))
            if counts["agree"] + counts["disagree"] == 0:
                raise runner.Refusal(f"no held-out {surface} record was scored", f"run training export with --kinds {surface} and --holdout PCT, then pass its holdout.txt")
            return 0
        file_index = training.index_files(index.index_dir(repo, env=env), checkout.fs.size)
        ticket_states = training.ticket_states(default_db_path(env), checkout.fs.size, repo) if "triage" in args.kinds else {}
        box_messages = Box(config.state_dir / BOX_DIR, checkout.fs).messages() if "triage" in args.kinds else ()
        files, counts = asyncio.run(
            training.render(
                store,
                checkout.git,
                repo,
                redactor,
                config.training_data,
                checkout.fs.read_bytes,
                args.kinds,
                args.holdout,
                args.trajectory,
                args.since,
                index=file_index,
                box_messages=box_messages,
                ticket_states=ticket_states,
            )
        )
        for name, data in files.items():
            checkout.fs.write(args.out / name, data)
        for line in training.report(counts):
            print(line)
        if args.require_records:
            missing = [kind for kind in args.kinds if counts[kind] == 0]
            if missing:
                raise runner.Refusal(f"no records for requested kinds: {', '.join(missing)}", "run more tickets with training_data.enabled, or drop the kind from --kinds")
        return 0

    def handle_context():
        return _run_context_suggest(config, repo, args.stem, env=env, fs=checkout.fs, require=args.require)

    def handle_doc_draft():
        from clutch.docs_agent.draft import DocDraftError, draft_document
        from clutch.driver import Driver

        async def run():
            session = build_control(checkout).providers
            try:
                llm = await _preflighted_llm(checkout, session)
                driver = Driver.from_config(config, journal=checkout.journal, llm=llm, env=env, clock=clock, sleep=checkout.sleep, fs=checkout.fs)
                return await draft_document(
                    driver,
                    repo / args.out,
                    args.sources,
                    repo,
                    checkout.fs,
                    type_tag=args.type,
                    audience_tag=args.audience,
                    tone_tag=args.tone,
                    example_paths=[repo / path for path in args.examples],
                    canonical_name=args.canonical,
                    overwrite=args.overwrite,
                    config=config,
                    root=repo,
                    exec_=checkout.exec_,
                    env=child_env(env, config, serving=None),
                    creator=index.default_creator,
                )
            finally:
                await session.close()

        try:
            result = asyncio.run(run())
        except DocDraftError as exc:
            return _fail("doc draft", str(exc))
        print(result.model_dump_json() if args.json else f"doc draft: {result.docset_dir}/{result.canonical_path} ({len(result.open_questions)} open questions)")
        return 0

    def handle_doc_model():
        from clutch.docs_agent.derive import DocDeriveError, derive_document, derive_stale_documents
        from clutch.docs_agent.fold import DocFoldError, apply_review_report, fold_derived
        from clutch.driver import Driver
        from clutch.llm import CONDUCT_FILE_BASENAMES

        async def run():
            session = build_control(checkout).providers
            try:
                llm = await _preflighted_llm(checkout, session)
                driver = Driver.from_config(config, journal=checkout.journal, llm=llm, env=env, clock=clock, sleep=checkout.sleep, fs=checkout.fs)
                if args.doc_verb == "fold":
                    base_text = None
                    if args.base:
                        base = repo / args.base
                        try:
                            if any(p.name.lower() in CONDUCT_FILE_BASENAMES or "reviews" in p.as_posix().lower().split("/") for p in (base, base.resolve())):
                                raise DocFoldError("Choose a derived snapshot outside reviews/ and omit conduct files")
                            base_text = base.read_bytes().decode()
                        except (OSError, UnicodeError) as exc:
                            raise DocFoldError(f"Supply a readable UTF-8 --base file: {exc}") from exc
                    return await fold_derived(driver, repo / args.path, base_text=base_text, clock=clock)
                if args.doc_verb == "apply":
                    return await apply_review_report(driver, repo / args.target, manifest_path=repo / args.docset if args.docset else None, clock=clock)
                try:
                    commit = await checkout.git.rev_parse(checkout.repo, "HEAD")
                except GitError:
                    commit = None
                if args.stale:
                    return await derive_stale_documents(driver, repo / args.docset, discard_edits=args.discard_edits, commit=commit, clock=clock)
                return await derive_document(
                    driver,
                    repo / args.docset,
                    args.type,
                    args.audience,
                    tone_tag=args.tone,
                    out_path=args.out,
                    example_paths=[repo / path for path in args.examples],
                    discard_edits=args.discard_edits,
                    commit=commit,
                    clock=clock,
                )
            finally:
                await session.close()

        try:
            result = asyncio.run(run())
        except (DocDeriveError, DocFoldError) as exc:
            return _fail(f"doc {args.doc_verb}", str(exc))
        if args.json:
            print(result.model_dump_json())
        elif args.doc_verb != "derive":
            print(f"doc {args.doc_verb}: {result.proposal_path} (patch: {result.patch_path})")
        else:
            drafts = result.rebuilt if args.stale else [result]
            if not drafts:
                print("doc derive --stale: none")
            for draft in drafts:
                print(f"doc derive: {draft.derived_path} ({draft.fidelity_verdict})")
        return 0

    handlers = {
        "doc": lambda: handle_doc_draft() if args.doc_verb == "draft" else handle_doc_model(),
        "context": handle_context,
        "index": handle_index,
        "meta": handle_meta,
        "backup": handle_backup,
        "training": handle_training,
        "evidence": handle_evidence,
        "host": lambda: {"docs": handle_docs, "doctor": handle_doctor, "antigravity": handle_antigravity}[args.host_verb](),
        "coverage": lambda: {"map": handle_covmap, "gate": handle_covgate}[args.coverage_verb](),
        "ticket": lambda: {"new": handle_new, "lint": handle_lint, "review": handle_review, "order": handle_order, "confirm": handle_verdict, "reject": handle_verdict}[args.ticket_verb](),
        "box": lambda: {"suggest": handle_suggest, "triage": handle_triage, "dismiss": handle_dismiss, "issue": handle_issue}[args.box_verb](),
        "config": lambda: {"init": handle_init_config, "update": handle_update_config, "migrate": handle_migrate_config}[args.config_verb](),
        "provider": lambda: {"install": handle_install, "probe": handle_probe}[args.provider_verb](),
        "prompt": handle_prompt,
        "view": lambda: {"snapshot": handle_watch, "watch": handle_watch, "stats": handle_stats, "status": handle_status, "events": handle_events}[args.view_verb](),
        "roadmap": handle_roadmap,
        "release": lambda: {"bump": handle_release, "publish": handle_publish, "ship": handle_ship}[args.release_verb](),
        "engine": lambda: {
            "stop": handle_control,
            "pause": handle_control,
            "resume": handle_control,
            "kill": handle_control,
            "retro": handle_retro,
            "calibrate": handle_calibrate,
            "serve": handle_serve,
            "run": handle_pipeline,
            "drain": handle_pipeline,
        }[args.engine_verb](),
    }

    try:
        if args.verb == "ticket" and args.ticket_verb in {"confirm", "reject"}:
            isatty, read_input = terminal if terminal is not None else (sys.stdin.isatty, input)
            if not (args.yes or args.extension) and not isatty():
                raise runner.Refusal("verdict requires an interactive terminal", "a human runs this in a terminal: `clutch ticket confirm|reject <stem>`")
        if (
            (args.verb == "coverage" and args.coverage_verb == "gate")
            or (args.verb == "backup" and args.backup_verb in {"install", "setup", "probe"})
            or args.verb == "host"
            or (args.verb == "provider" and args.provider_verb == "install")
            or (args.verb == "config" and args.config_verb in {"init", "migrate"})
            or (args.verb == "box" and args.box_verb == "issue")
            or (args.verb == "ticket" and args.ticket_verb == "new")
        ):
            return handlers[args.verb]()
        config = load_config(args.config, cwd=repo)
        if args.verb == "engine" and args.engine_verb in {"drain", "serve"} and args.detach:
            return handle_detach()
        if args.verb in {"config", "provider", "prompt"}:
            return handlers[args.verb]()
        exec_ = exec_ if args.verb == "backup" and exec_ is not None else SubprocessExec()
        checkout = runner.Checkout(
            repo=repo,
            config=config,
            env=env,
            exec_=exec_,
            git=Git(
                exec_,
                env={
                    **child_env(env, config),
                    **({"GIT_OPTIONAL_LOCKS": "0"} if (args.verb == "view" and args.view_verb in {"watch", "snapshot"}) or (args.verb == "ticket" and args.ticket_verb == "lint") else {}),
                },
                timeout=GIT_TIMEOUT_S,
            ),
            journal=Journal(config.state_dir, clock),
            fs=LocalFileSystem(),
            clock=clock,
        )
        return handlers[args.verb]()
    except BackupError as exc:
        return _fail("backup", f"{exc.message} -- {exc.paved_road}")
    except RcloneError as exc:
        return _fail("backup", f"{exc} -- check rclone installation and remote configuration, then retry clutch backup")
    except (OSError, EOFError, GitError) as exc:
        if args.verb != "backup":
            raise
        return _fail("backup", f"{type(exc).__name__} -- check local files and remote access, then retry clutch backup")
    except UnknownBoxId as e:
        return _fail(args.verb, f"{e} -- name ids that clutch view status lists")
    except (ConfigError, runner.Refusal, LockHeld, JournalCorruption, ProviderSetupError, ExecutableNotFound) as e:
        path = "engine retro" if args.verb == "engine" and args.engine_verb == "retro" else "coverage map" if args.verb == "coverage" and args.coverage_verb == "map" else args.verb
        road = f" -- repair the selected config and retry {path}" if path in {"engine retro", "coverage map", "backup"} and isinstance(e, ConfigError) else ""
        return _fail(args.verb, f"{e}{road}")


async def _review(checkout: runner.Checkout, stem: str) -> int:
    from clutch.driver import Driver

    # Preserve stem, existence and settled refusal precedence before reading main.
    admission = review_admission(stem, admission_facts(()), True, None)
    if admission.outcome == "refuse":
        raise runner.Refusal(admission.message, admission.paved_road)
    path = checkout.repo / ticket_path(stem)
    history = checkout.journal.read() if path.is_file() else ()
    facts = admission_facts(history)
    states = facts.states
    admission = review_admission(stem, facts, path.is_file(), None)
    if admission.outcome == "refuse":
        raise runner.Refusal(admission.message, admission.paved_road)
    try:
        text = await checkout.git._run(checkout.repo, "show", f"main:{ticket_path(stem)}")
    except GitError as exc:
        raise runner.Refusal(f"cannot read {ticket_path(stem)} on main", "commit the ticket on main before review") from exc
    try:
        ticket = validate_ticket(stem, text, checkout.repo)
    except TicketInvalid as exc:
        ticket = exc.findings
    admission = review_admission(stem, facts, True, ticket)
    if admission.outcome == "refuse":
        raise runner.Refusal(admission.message, admission.paved_road)
    unmerged = [dep for dep in ticket.depends if states.get(dep) != "merged"]
    session = build_control(checkout).providers
    try:
        llm = await _preflighted_llm(checkout, session)
        driver = Driver.from_config(checkout.config, journal=checkout.journal, llm=llm, env=checkout.env, clock=checkout.clock, sleep=checkout.sleep, fs=checkout.fs)
        verdict = await requisition.review_with_identity(
            driver,
            git=checkout.git,
            config=checkout.config,
            history=history,
            repo=checkout.repo,
            stem=stem,
            text=text,
            specs_dir=runner.SPECS_DIR,
            coverage_map=checkout.config.state_dir / "coverage-map.json" if checkout.config.review.coverage_map is not None else None,
            tier=checkout.config.routing_default_tier,
            stem_slot=f"review-{stem}",
            run_seq=len(history),
            attempt=0,
            call_seq=1,
            expected_budget="surface",
            prior=await requisition.prior_review(checkout.git, checkout.repo, history, stem, text),
        )
    finally:
        await session.close()
    if unmerged:
        print(f"review {stem}: provisional, not recorded -- depends on unmerged {', '.join(unmerged)}; the drain reviews it again before its first run")
    else:
        # A journaled approval would let the drain skip its review.
        checkout.journal.append(
            EventType.SIGNAL,
            {
                "signal": "requisition_verdict",
                "verdict": verdict.verdict,
                "findings": [{"code": f.code, "message": f.message} for f in verdict.findings],
                "ticket_sha": verdict.ticket_sha,
                "provider": verdict.provider,
                "model": verdict.model,
                "spec_version": verdict.spec_version,
                "input_identity": verdict.input_identity,
            },
            ticket=stem,
        )
    print(f"review {stem}: {verdict.verdict} -- {verdict.summary}")
    for finding in verdict.findings:
        location = f" {finding.path}:{finding.line}" if finding.path and finding.line is not None else f" {finding.path}" if finding.path else ""
        print(f"- [{finding.code}]{location} {finding.message} ({finding.paved_road})")
    return 0 if verdict.verdict == "approve" else 1


async def _submit_engine(checkout, exc, verb, *, stem=None, extension=False, ids=None, reason=None):
    return await runner.submit_engine(
        checkout, exc, verb, stem=stem, extension=extension, ids=ids, reason=reason, read_active_fn=control.read_active, publish_fn=control.publish_request, uuid_fn=uuid4
    )


async def _retro(checkout, pipeline, *, config_path=None):
    return await runner.run_or_submit_retro(
        checkout, pipeline, config_path=config_path, lock_ctx_factory=_locked, build_control_fn=build_control, config_reloader_fn=_config_reloader, submit_fn=_submit_engine, reap_fn=runner.reap
    )


def stuck_ceiling_finding(stuck_minutes: int, ceiling: int) -> str | None:
    return tickets.stuck_ceiling_finding(stuck_minutes, ceiling)


async def _lint(checkout: runner.Checkout, stems: Sequence[str]) -> int:
    result = await tickets.lint_tickets(
        checkout,
        stems,
        admission_facts_fn=admission_facts,
        lint_admission_fn=lint_admission,
        validate_fn=validate_ticket,
        lint_fn=lint_findings,
        evidence_fn=evidence_findings,
        stuck_ceiling_fn=stuck_ceiling_finding,
    )
    return result["exit_code"]


async def _stats(checkout, events, now, window):
    from clutch import stats

    return await stats.collect_stats(checkout, events, now, window)


async def _status(checkout: runner.Checkout):
    from clutch.box import BOX_DIR, Box, RereportJournal
    from clutch.retro import production_evidence, project_window
    from clutch.specs import load_spec

    events = checkout.journal.read()
    window = project_window(events)
    await production_evidence(window, checkout)
    spec = load_spec((runner.SPECS_DIR / "retro.md").read_text())
    provenance = {"head": await checkout.git.rev_parse(checkout.repo, "HEAD"), "spec_version": spec.meta.version, "at": checkout.clock().isoformat()}
    return project(
        events,
        alive=observe.lock_holder(checkout.config.state_dir) is not None,
        window=window,
        provenance=provenance,
        box=Box(checkout.config.state_dir / BOX_DIR, checkout.fs, rereport=RereportJournal(checkout.journal)),
        policy=checkout.config.box_policy,
        overdue=overdue(events, checkout.config).values(),
    )


def _engine_signals(stop: Callable[[], None]) -> Callable[[], None]:
    """Real signal delivery is composed here, alongside the other operating-system seams."""
    loop = asyncio.get_running_loop()
    previous = {sig: signal.getsignal(sig) for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)}
    for sig in previous:
        loop.add_signal_handler(sig, stop)

    def restore() -> None:
        for sig, handler in previous.items():
            loop.remove_signal_handler(sig)
            signal.signal(sig, handler)

    return restore


async def _control(checkout: runner.Checkout, verb: str) -> int:
    result = await runner.control_engine(checkout, verb, lock_factory=Lockfile, submit_fn=_submit_engine)
    if result["status"] == "submitted":
        print(f"{verb} submitted: {result['request_id']}")
    else:
        print(f"nothing running to {verb}")
    return 0


async def _verdict(checkout, stem, verb, read_input, yes, extension, *, reason=None):
    if findings := stem_findings(stem):
        raise runner.Refusal(findings[0].message, findings[0].paved_road)
    history = checkout.journal.read()
    queued = reject_queue(history).get(stem)
    path = checkout.repo / ticket_path(stem)
    if queued is not None:
        preview = f"Reject queue: {queued.get('to', 'unknown')} -- {queued.get('reason', 'reason unavailable')}"
    elif path.is_file():
        split = split_frontmatter(path.read_text())
        data, errors = _load_frontmatter(split[0], str(path)) if split else (None, [True])
        if errors:
            raise runner.Refusal(f"{ticket_path(stem)} has invalid frontmatter", "fix the ticket and retry the verdict")
        preview = f"ticket state: {data.get('state', 'unknown')}"
    else:
        preview = "no ticket file"
    print(f"{stem}: {preview}")
    try:
        answer = "y" if yes or extension else read_input(f"{verb} {stem}? [y/N] ")
    except EOFError:
        answer = ""
    if answer.strip().lower() not in {"y", "yes"}:
        print("verdict aborted")
        return 1
    result = await runner.submit_verdict(stem, checkout, kill=verb == "reject", extension=extension, reason=reason, submit_fn=_submit_engine)
    if result["submitted"]:
        print(f"{verb} submitted: {result['request_id']} -- `clutch view status` shows the outcome")
    elif result["output"]:
        print(result["output"], end="")
    return result["outcome"]


def _order(checkout, stem, priority, runs_before):
    tickets.order_ticket(
        checkout,
        stem,
        priority=priority,
        runs_before=runs_before,
        empty_road="supply --priority or --runs-before",
        stem_findings_fn=stem_findings,
        admission_facts_fn=admission_facts,
        lock_holder_fn=observe.lock_holder,
        order_admission_fn=order_admission,
        order_fn=order,
        validate_fn=validate_ticket,
    )
    fields = ([f"priority: {priority}"] if priority is not None else []) + ([f"runs before: {', '.join(runs_before) or '(cleared)'}"] if runs_before is not None else [])
    print(f"ordered {stem}: {'; '.join(fields)}")
    return 0


def _new(repo: Path, stem: str, kind: str = "feature", evidence: Sequence[str] = (), reference: Sequence[str] = (), inputs: Sequence[str] = ()) -> int:
    rel, guide, findings = tickets.new_ticket(
        repo,
        stem,
        kind,
        evidence=evidence,
        reference=reference,
        inputs=inputs,
        fs=LocalFileSystem(),
        template_fn=template,
        validate_fn=validate_ticket,
        lint_fn=lint_findings,
        evidence_fn=evidence_findings,
        missing_evidence_fn=missing_evidence_findings,
    )
    print(f"authored {rel}")
    print(f"read the ticket authoring guide before filling sections: {guide}")
    if findings:
        print(f"fill these before `engine run {stem}`:")
        for f in findings:
            print(f"- {f.message} ({f.paved_road})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
