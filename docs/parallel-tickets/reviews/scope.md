<!-- clutch:meta
schema: clutch.meta/1.0
kind: plan
purpose: Scope lens review of the parallel-tickets plan: verdict TRIMMABLE, flags NO-METRIC, recommends dropping the prior-diff lift and deferring retro conflict-path proposals.
relates: [docs/parallel-tickets/plan.md, docs/parallel-tickets/reviews/buildability.md]
owner: engine
verified: 6b196d99
hash: 84608743fbae9ce4dfefbb06ec9ffea9aade0ce71335995f197e9e642cf4d806
-->
# scope review of plan.md

Verdict: TRIMMABLE

Metric status: NO-METRIC was found and is flagged on its own. The plan's goal is to let `serve` run several tickets at once (L10-L12). It never names the quantity it improves, sets no target, and measures nothing of the kind. Wall-clock time is only implied: L87 says model calls are "most of a run's wall time", and L90 says "Parallel runs still save time". Section 8 (L132-L135) counts contention, not throughput. Members 1 and 2 took the implied wall time as the metric, and member 0 did not. Verdict: TRIMMABLE. Three of three reviewers agree on one cut: the `prior-diff` lift kind and its Implement prompt input (section 6). Its steelman does find a load, since re-deriving the code is cheaper with a reference copy, so the plan is not GOLD-PLATED. Trimming it keeps step 3's contract of a fresh Implement from current main with a full review (L104, L115). Two of three reviewers also agree to defer `retro-conflict-path-proposals` (L135) until ticket 7's A0 reading shows a chronic conflict path. Member 0's chain-order cut moves to findability, because the owner's decision and its 2026-11-22 revision under Open decisions item 2 justify it. Minimal plan, in order: (0) add one line to the intro stating the metric, for example merged tickets per serve-hour at max_runs=2 against single-flight, and record it in section 8 from run timestamps; (1) the merged groundwork stays as it is: tickets 1, 3, 4, 5, 6, 7 and 9 and the roadmap prerequisites (Status L16); (2) `serve-dispatch-returns-on-slot` (row 166), which most directly buys wall time by letting runs overlap; (3) `conflict-discard-rerun` (ticket 8) carrying only `run.md` and the `review.md` findings, with no `prior-diff` lift, no `clutch/stages.py` lift-kind edit, and the `CONFLICT_RERUN_LIMIT` cap kept; (4) `parallel-gate-merge-count` (row 168), as the plan lists it. Deferred: `retro-conflict-path-proposals`, to be authored only if A0 records a chronic path. Low-confidence single findings (starvation guard, `running`-writer dedup) and the dropped findings stay outside the plan and keep their dispositions for the owner.

## cut

Agreement: models

| Provider | Model | Verdict |
| --- | --- | --- |
| claude | claude-opus-5-5 | - |
| codex | gpt-6.3-astra | TRIMMABLE |
| codex | gpt-6.2-sol | TRIMMABLE |

## synthesis

| Provider | Model | Verdict |
| --- | --- | --- |
| claude | claude-opus-5-5 | TRIMMABLE |

## Ranked clusters

- [1] **Blocking** L10-L12 — The goal is stated: several tickets at a time in `serve`, behind an experimental switch (L10-L12). The metric is not. Wall time is implied at L87 and L90 but never defined, given a target, or measured. Section 8 (L132-L135) counts hot paths and conflict facts, not throughput or time saved. I checked this against the document and confirmed it. Without a metric, cost cannot be ranked against contribution. Steelman: the owner decision at L35 is the justification for the plan, and the wall-time wording at L87 and L90 makes the metric inferable, which is how members 1 and 2 read it. Loss from fixing it: one sentence and one measurement line. Convergence: 1 of 3 explicitly, while 2 of 3 inferred an unstated wall-time metric, which confirms that the document does not state one. — Disposition: shrink (state it). Under the intro, add one line naming the metric and baseline, for example 'Optimize: merged tickets per serve-hour at max_runs=2 versus single-flight'. Extend section 8 to compute it from existing run timestamps.
- [3] L108-L115 — 3 of 3. Section 6 adds a `prior-diff` lift kind stored at `attempts/<n>/prior.diff`, a filtered copy of the discarded diff, and a new Implement prompt section (L113-L115). Ticket 8 carries this work (L159), and it widens the fence: `clutch/stages.py` for the lift kind, plus an `implement.md` bump that must wait behind `graphics-render-check` (L162, L164). Step 3 needs only a fresh Implement from current main (L104), and `run.md` plus the `review.md` findings already carry the discarded run's decisions (L112). Verification: section 6 gives no incident or measured re-derivation cost, and the 13 conflict facts are still unread (L38). Steelman: the reference copy may save effort on files that did not conflict, and the 'do not copy blindly' framing deals with the cherry-pick risk (L115). That load is real but small, so the class is gold-plating, not untraceable. Loss: a rerun may take longer to rebuild edits that did not conflict. — Disposition: shrink section 6 and ticket 8 to pass on only `run.md` and the `review.md` findings. Delete the L113 bullet, the `prior.diff` storage, the matching prompt input, and `clutch/stages.py (lift kind)` from the ticket 8 fence notes. Keep the rule against applying discarded code and keep the full review. Re-add the diff lift only if the conflict facts show reruns are frequent and slow.
- [2] L132-L135 — 2 of 3. A retro that proposes `merge.strategies` entries or file splits for paths that conflict often (L135; remaining as `retro-conflict-path-proposals`, row 167 at L16) is being built before there is any evidence that a path conflicts chronically. The 13 `merge_conflict_facts` events are unread, and ticket 7's A0 step (L38, L158) is the step that would establish chronicity. This repo declares no strategies (`merge: {}`, L26). Verification: section 8 gives no observed recurring conflict, and L38 itself quotes the design record's condition, which is to wait for 'the first chronically re-resolved conflict'. Steelman: real conflict records separate repeated merge trouble from fences that are merely popular (L168), and L170 already routes bad model resolutions to retro. Loss: a person finds recurring conflict paths by hand. The conflict steps (L92-L106) still handle every conflict. — Disposition: defer. Make `retro-conflict-path-proposals` conditional on ticket 7's A0 result, and author it only if A0 or the serve trial records a chronic path. Reword L135 to say 'If A0 finds a chronic path, a later ticket adds retro proposals.' Keep collecting conflict facts and keep the hot-paths view.

## Findability

- [1] L73-L74 — m0:F3 proposes cutting `chain(t)` and the `-chain` sort key. Section 3 justifies chain only as 'how much work waits behind t'. The load-bearing justification is elsewhere: Open decisions item 2 records the owner's 2026-11-13 decision on chain-order scope and its 2026-11-22 revision to apply chain order within each priority only. That makes it a deliberate, maintained owner choice, not an unexplained feature. A reader of section 3 would not look for it under Open decisions. Chain order also merged with rows 42-48 (L16). — Disposition: keep the feature. In section 3, add a pointer next to the `chain(t)` bullet: 'Owner decision; see Open decisions item 2 (within-priority only since 2026-11-22).'

## Low confidence

- [1] L76 — Single reviewer. The starvation guard (a candidate skipped `SKIP_LIMIT`=3 times becomes a barrier) protects against wide-fence starvation. Risks (L166-L171) does not list that failure, and at `max_runs`=2 only one run can block a candidate. Steelman: L75-L76 describes a wide-fence ticket being skipped repeatedly while narrower tickets fill the slots, and the design record's concern with starvation (D2, L29) makes the guard relevant. The guard shipped with `chain-order` and `serve-parallel-fill-slots` (L16), so removing it means reverting merged code. Loss: a wide-fence ticket could wait several rounds. Skips are already logged to the engine log, so the case is observable. — Disposition: defer, subject to owner confirmation. Either keep the guard and add a Risks line on wide-fence starvation as the guard's justification, or remove the barrier and file the risk when engine-log skip counts show it.
- [1] L83 — Single reviewer. Ticket 6 also folds roadmap §2.1 row 9 into one `running` transition writer in `runner.run_ticket`, which widens its fence to `clutch/runner.py` (L164). The `eligible()` merge is coupled to the overlap skip (L62), but the writer dedup is not. Status (L16) reports rows 42-48 as merged, which suggests ticket 6 has landed, so a resequence would now only matter for ticket authoring history. — Disposition: resequence if ticket 6 is unmerged: split the single `running` writer into its own row 9 chore ahead of ticket 6 and keep the `eligible()` merge. If ticket 6 is merged, record the coupling as a note and take no action.

## Dropped findings

- m0:F5 — The disposition conflicts with the document. Status L16 reports the hot-paths view as merged, and its stated purpose at L134 ('which files to split next') together with the over-serialization risk at L168 gives it load. Deferring a shipped P3 view rests on reviewer opinion, and no other reviewer raised it.
- m0:F8 — The reviewer labeled it an out-of-scope correctness note (the Status date in the Status section at L16 versus the 2026-11-22 revision at L178). It is not a scope or sequencing cut. It is worth fixing in an ordinary documentation edit.
- m2:S2 — This is a confirmation, not a cut: it says to retain the bounded model step. No reviewer proposed cutting step 2, and the document supports keeping it (L20, L126, L168, L170), so it is not a cluster or a disagreement.

## Disagreements

- Metric: member 0 reports NO-METRIC because the document states no metric (L10-L12). Members 1 and 2 inferred 'run wall time' from L87-L90 and ranked against it without a target. The document implies wall time but never defines or measures it, so the owner should state it.
- Disposition of the prior-diff cluster (L108-L115): member 0 says defer (re-add the lift if reruns prove frequent and slow), while members 1 and 2 say shrink (remove it permanently and pass on only run.md and review.md). Both remove it from the current plan. They differ on whether it can come back.
- Overall verdict: members 1 and 2 returned TRIMMABLE, and member 0 returned no verdict, leading with NO-METRIC and skipping the ranking tier.
