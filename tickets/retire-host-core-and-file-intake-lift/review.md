# Review: rma

The lift retirement removes every `ticket-plane/<stem>/<attempt>/checks|review` commit and completion, but out-of-fence consumers (`clutch/triage.py`, `clutch/retro.py`, `clutch/stats.py`) still treat those completions as their only evidence, so escape attribution, the retro scorecard and stats go silently empty in production, and the fenced tests hide this by injecting fake lift completions.

## Findings

- [ticket] clutch/triage.py:- `_passed_surfaces` (lines 145-173) finds Check and Review evidence only through `ticket-plane/{stem}/{attempt}/checks|review` effect completions and their commits (`git show {commit}:{path}`). The diff deletes `lift_outbox`, so these completions are never written again. Every merged ticket now attributes zero passed surfaces, which breaks resolved-bug escape attribution. `clutch/triage.py` is outside the scope fence. (do instead: Add `clutch/triage.py` to the fence and give escape attribution a lift-free evidence source (for example journaled invoice and review bodies, or the squash trailers plus journaled LLM review completions), or split that work into a ticket this one depends on.)
- [ticket] clutch/retro.py:- `production_evidence` (line 226) builds the scorecard, test-timing and coverage observations only from `ticket-plane/{stem}/.../checks` completions and `git show {commit}:tickets/<stem>/checks.json`. With the checks lift gone, the retro scorecard has no invoices in production. `clutch/retro.py` is outside the scope fence. (do instead: Fence `clutch/retro.py` and move the scorecard's invoice evidence to a source that survives worktree removal (for example a journaled checks invoice), or file and depend on a ticket that does.)
- [ticket] clutch/stats.py:- Lines 204, 268, 305 and 397 select `ticket-plane/[^/]+/\d+/checks` effect completions for their stats projections. None are produced after this diff, so those stats are always empty. `clutch/stats.py` is outside the scope fence. (do instead: Fence `clutch/stats.py` and re-source these projections from lift-free evidence in the same change, or through a dependency ticket.)
- [ticket] tests/loop_helpers.py:245 The new `historical_outbox` helper fakes a `ticket-plane/{stem}/{attempt}/{kind}` EFFECT_COMPLETION and a `git show` override so that `test_triage.py`, `test_scorecard.py` and `escape_rig` keep passing. Production never writes these completions any more, so the helper masks the triage and retro breakage. `escape_rig` also flips the `merge_base` fake from `b` to `a` and filters `tickets/` out of `merge_squash` for the same purpose. (do instead: Remove the fake lift completions and the fake changes. Once the consumers read lift-free evidence, have the tests drive the real production evidence path.)
- [ticket] tests/harness/host_loop.py:209 The escape wait drops the `e.body['result'].get('matches')` requirement, so the host-loop harness now accepts an escape attribution that matched nothing. This weakens the assertion that would expose the triage break above. (do instead: Keep requiring a matching escape attribution, and fix triage evidence so it still matches without lift commits.)
- [ticket] tests/integration/test_scorecard.py:51 `invoice()` and `resolve_gate()` call `historical_outbox` after `check` to inject the checks lift completion that production no longer creates. The scorecard test therefore passes while the production retro scorecard is empty. (do instead: Drop the injection and assert the scorecard from the evidence production actually writes, after `clutch/retro.py` is re-sourced.)
- [ticket] tests/integration/test_triage.py:339 `test_resolved_bug_escape_attribution` now supplies its later checks evidence through `historical_outbox` (a fabricated `ticket-plane/candidate/1/checks` completion), and `escape_rig` fabricates attempt-0 checks and review completions. Production escape attribution would find none of them. (do instead: Exercise attribution against the evidence production writes, once `clutch/triage.py` reads lift-free evidence.)

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "eeac1896aa3d87196f55d09db5f45f81fcf011b3",
  "stem": "retire-host-core-and-file-intake-lift",
  "reviewed_sha": "eeac1896aa3d87196f55d09db5f45f81fcf011b3",
  "summary": "The lift retirement removes every `ticket-plane/<stem>/<attempt>/checks|review` commit and completion, but out-of-fence consumers (`clutch/triage.py`, `clutch/retro.py`, `clutch/stats.py`) still treat those completions as their only evidence, so escape attribution, the retro scorecard and stats go silently empty in production, and the fenced tests hide this by injecting fake lift completions.",
  "findings": [
    {
      "code": "ticket",
      "path": "clutch/triage.py",
      "line": null,
      "message": "`_passed_surfaces` (lines 145-173) finds Check and Review evidence only through `ticket-plane/{stem}/{attempt}/checks|review` effect completions and their commits (`git show {commit}:{path}`). The diff deletes `lift_outbox`, so these completions are never written again. Every merged ticket now attributes zero passed surfaces, which breaks resolved-bug escape attribution. `clutch/triage.py` is outside the scope fence.",
      "paved_road": "Add `clutch/triage.py` to the fence and give escape attribution a lift-free evidence source (for example journaled invoice and review bodies, or the squash trailers plus journaled LLM review completions), or split that work into a ticket this one depends on.",
      "kind": null,
      "unit": null
    },
    {
      "code": "ticket",
      "path": "clutch/retro.py",
      "line": null,
      "message": "`production_evidence` (line 226) builds the scorecard, test-timing and coverage observations only from `ticket-plane/{stem}/.../checks` completions and `git show {commit}:tickets/<stem>/checks.json`. With the checks lift gone, the retro scorecard has no invoices in production. `clutch/retro.py` is outside the scope fence.",
      "paved_road": "Fence `clutch/retro.py` and move the scorecard's invoice evidence to a source that survives worktree removal (for example a journaled checks invoice), or file and depend on a ticket that does.",
      "kind": null,
      "unit": null
    },
    {
      "code": "ticket",
      "path": "clutch/stats.py",
      "line": null,
      "message": "Lines 204, 268, 305 and 397 select `ticket-plane/[^/]+/\\d+/checks` effect completions for their stats projections. None are produced after this diff, so those stats are always empty. `clutch/stats.py` is outside the scope fence.",
      "paved_road": "Fence `clutch/stats.py` and re-source these projections from lift-free evidence in the same change, or through a dependency ticket.",
      "kind": null,
      "unit": null
    },
    {
      "code": "ticket",
      "path": "tests/loop_helpers.py",
      "line": 245,
      "message": "The new `historical_outbox` helper fakes a `ticket-plane/{stem}/{attempt}/{kind}` EFFECT_COMPLETION and a `git show` override so that `test_triage.py`, `test_scorecard.py` and `escape_rig` keep passing. Production never writes these completions any more, so the helper masks the triage and retro breakage. `escape_rig` also flips the `merge_base` fake from `b` to `a` and filters `tickets/` out of `merge_squash` for the same purpose.",
      "paved_road": "Remove the fake lift completions and the fake changes. Once the consumers read lift-free evidence, have the tests drive the real production evidence path.",
      "kind": null,
      "unit": null
    },
    {
      "code": "ticket",
      "path": "tests/harness/host_loop.py",
      "line": 209,
      "message": "The escape wait drops the `e.body['result'].get('matches')` requirement, so the host-loop harness now accepts an escape attribution that matched nothing. This weakens the assertion that would expose the triage break above.",
      "paved_road": "Keep requiring a matching escape attribution, and fix triage evidence so it still matches without lift commits.",
      "kind": null,
      "unit": null
    },
    {
      "code": "ticket",
      "path": "tests/integration/test_scorecard.py",
      "line": 51,
      "message": "`invoice()` and `resolve_gate()` call `historical_outbox` after `check` to inject the checks lift completion that production no longer creates. The scorecard test therefore passes while the production retro scorecard is empty.",
      "paved_road": "Drop the injection and assert the scorecard from the evidence production actually writes, after `clutch/retro.py` is re-sourced.",
      "kind": null,
      "unit": null
    },
    {
      "code": "ticket",
      "path": "tests/integration/test_triage.py",
      "line": 339,
      "message": "`test_resolved_bug_escape_attribution` now supplies its later checks evidence through `historical_outbox` (a fabricated `ticket-plane/candidate/1/checks` completion), and `escape_rig` fabricates attempt-0 checks and review completions. Production escape attribution would find none of them.",
      "paved_road": "Exercise attribution against the evidence production writes, once `clutch/triage.py` reads lift-free evidence.",
      "kind": null,
      "unit": null
    }
  ],
  "spec_version": "1.9",
  "provider": "claude",
  "model": "claude-opus-5-5",
  "verdict": "rma"
}
```
