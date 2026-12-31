<!-- clutch:meta
schema: clutch.meta/1.0
kind: plan
purpose: Synthesized scope review of the training-data plan. Verdict: NO-METRIC, with scope TRIMMABLE. It cuts the ./dev.py training twins, defers the conflict kind until merge-model-resolve exists, keeps preference pairs and records a minimal plan.
relates: [docs/training-data/plan.md, docs/training-data/reviews/buildability.md]
owner: engine
verified: ce8ee3a5
hash: 11ced19db955924b50c893ffdd530d7fefb0e047bb89cebaace37753074a0ea3
-->
# scope review of plan.md

Verdict: NO-METRIC

Scope is TRIMMABLE, and the NO-METRIC defect is flagged separately and blocks ranking. All three reviewers agree the plan states goals but no optimization metric (cluster 1, 3/3). The goals are a flywheel of retrieval plus tuning a small local model on narrow, high-volume surfaces like triage, ticket review and first-pass code review (L12-L14). Retrieval is called 'the cheapest win' (L117), and the eval scores (L119) measure a model after export, but neither says how to rank or order deliverables. So only the traceability tier applies and the inversion and simplification ranking stays deferred. Three clusters survive at 2/3. First, the `./dev.py training-export` and `training-eval` twins of the `clutch training` verbs: re-running the steelman search finds no line in the document that justifies a second entry point, so the disposition is cut. Second, the `conflict` record kind, whose producer `merge-model-resolve` does not exist yet and which traces to no named tuning surface: the disposition is defer. Third, the `preference` kind, which is COUPLED to the owner's 2026-11-13 decision in the departures table (L58) and to the attempt manifest's reason for existing (L49): the disposition is keep. No cluster is a 3/3 untraceable feature with an empty steelman, so the plan is not GOLD-PLATED. Every disposition keeps the stated goals. Status (L18) reports these rows already merged, so the trims are retrospective edits to the document and follow-up rows, not a stop on in-flight work. Metric status: none is stated. The owner must add one line under the opening paragraph, for example 'Optimize: time until a host can measure a local model on one narrow surface with training eval', before the ranking tier can run. MINIMAL PLAN, in order: (1) `training-config` (Section 1). (2) `training-attempt-manifest` (Section 2), kept because preference pairs need the rejected diff. (3) `training-export` limited to the `triage`, `review`, `ticket` and `preference` kinds, both output formats, the ticket-level `--holdout` split and the second scrub with its drop count, plus the provider-terms notice. (4) `training-eval` on the narrow surfaces (verdict match for review, triage and requisition). (5) `training-docs`. Outside the minimal plan: the dev.py twins are cut, and the `conflict` kind and its skip-with-count path are deferred to a row that depends on `merge-model-resolve`. The `implement` kind with implement check-pass-rate eval, the `diagnosis` kind and the export's file-purpose join are single-reviewer low-confidence items; they stay out of the minimal plan until the owner states a metric that ranks them.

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
| claude | claude-opus-5-5 | NO-METRIC |

## Ranked clusters

- [3] **Blocking** L12-L14 — 3/3 convergence, blocking. The document states goals (a flywheel, retrieval, narrow-surface tuning) but no optimization metric for choosing between deliverables or ordering them. Re-running the steelman: 'cheapest win' (L117) is a qualitative remark. Agreement scores and check pass rate (L119) score a model after export and do not rank implementation work. Decision 2 (L166) treats eval as the measure that replaces a guess, but that measure is for the model, not the plan. None of these is a stated metric. Loss from adding one: none. It only makes the ranking tier possible. — Add one line under the opening paragraph that names the optimization metric, chosen by the owner, e.g. 'Optimize: the time until a host can measure (training eval) a local model on one narrow surface.' Use it to explain the ticket priorities in the ticket breakdown, then re-run the ranking tier.
- [2] L136 — 2/3 convergence, untraceable. 'Where each piece lives' adds `./dev.py training-export` and `training-eval` beside the `clutch training export` and `clutch training eval` verbs, and ticket rows 3 and 4 repeat them. The full operator workflows at L95 and L119 use only the grouped CLI. Re-running the steelman found no line explaining why a second launcher is needed. Loss: two developer shortcuts. No goal depends on them. — cut: delete 'plus `./dev.py training-export` and `training-eval`' from the CLI verbs row at L136 and the dev.py mentions in ticket rows 3 and 4 (L148-L149). Keep `clutch training export` and `clutch training eval` as the only entry points.
- [2] L105 — 2/3 convergence, untraceable. The `conflict` record kind commits to an input shape, a resolution label and skip-with-count machinery before its producer `merge-model-resolve` exists (L22). Merge resolution is not among the narrow surfaces named at L14 or L118, and eval has no conflict mode (L119). Steelman: L22 cites the dependency deliberately, and Status (L18) shows `training-export-conflict` already merged, so the owner chose to build it. The conflict discard-and-rerun capture at L91 serves the separate negative-example requirement and is not affected. Loss: ready-made resolution examples and the unavailable-record count. Goals survive. — defer: drop the `conflict` row and its skip-with-count path from the 0.5.0 kinds table and open a row that depends on `merge-model-resolve`. Keep terminal capture of conflict discard-and-rerun at L91.
- [2] L100 — 2/3 convergence. The `preference` kind (rejected diff vs accepted diff) is diff-level and does not serve the narrow surfaces directly. But the departures table records the owner's 2026-11-13 decision to build preference pairs and training exports (L58). L31 names pairs as clutch's distinctive asset, and gap 1 (L49) is the main reason for the attempt manifest. The shared export mechanisms are also load-bearing. The holdout file feeds eval (L109, L119), and the second scrub answers the exposure of secrets and customer data (L52, L126). Loss if cut: preference tuning, the attempt manifest's reason to exist, independent evaluation and export safeguards. Those losses would undermine the stated goals. — keep: no edit. Keep the ticket-level holdout split, the export scrub and both output formats in `training-export`. If the `implement` deferral (m0:F2) is applied, note at L100 that preference records are exported for hosts to store, with no in-clutch eval mode until implement eval returns.

## Findability


## Low confidence

- [1] L99 — 1/3, m0 only. The `implement` kind targets the full tool-call trajectory plus the diff, which amounts to general code generation. L14 says hundreds of tickets will not train a general coding model, and L118 names only triage, review and ticket as surfaces to tune. The implement check-pass-rate eval at L119 is the costliest replay path. Re-running the steelman: L12 aims at a model that 'takes over part of its future work', L29 lists the trajectory as a labelled asset, and decision 1 (L165) chose the full trajectory. So the feature has some traceable load, but L165's `--no-trajectory` flag for review- and triage-only tuning concedes that the narrow surfaces do not need it. — defer, pending owner confirmation: move the `implement` kind and the implement check-pass-rate eval mode to a later row that runs after `training-eval` has shown one narrow surface working. Remove them from ticket rows 3 and 4 (L148-L149).
- [1] L104 — 1/3, m0 only. The `diagnosis` kind traces to no surface the document commits to tuning (L14, L118) and has no eval mode (L119). Steelman: L30 lists diagnosis as part of the labelled outcome, and 'whether the next attempt succeeded' is a free label. Loss: one record kind with no stated consumer. — defer: remove `diagnosis` from the 0.5.0 kinds table and add a later roadmap row once a host routes diagnosis to a local model.
- [1] L117 — 1/3, m1 only. The flywheel section says the export joins the project index's file purposes onto its records. The record definitions at L95-L111 name no use for those annotations, and the Roadmap section at L22 lists no dependency on `docs/annotations-index-plan.md` for export. Verification confirms the missing dependency. Steelman: L14 stresses that the host's own conventions matter, and file purposes could add project context. Loss: exported examples lose file-purpose context, while `clutch context suggest` still provides retrieval. — shrink: remove the file-purpose join from export at L117, or list the annotations-index dependency in the Roadmap section at L22 and name the record field that consumes it in Section 3. Keep `clutch context suggest` as the retrieval path.

## Dropped findings


## Disagreements

- Conflict kind disposition (L105): m0:F5 would drop the kind and open a new row that depends on `merge-model-resolve`. m2:scope-02 would defer it to the `training-export-conflict` work, while noting that Status (L18) already reports that row merged, which makes the edit retrospective. The owner has to choose between removing merged code and keeping it dormant behind its skip-with-count path.
- NO-METRIC paved road (L12-L14): m0:F1 proposes a specific metric (time until a host can measure a local model on one narrow surface). m1:scope-01 asks the owner to choose one and use it to explain ticket priorities. m2:scope-01 only defers ranking until a metric exists. All three agree ranking must wait.
- Preference kind (L100): m0:F3 keeps it only because of the owner decision at L58 and its coupling to the attempt manifest, and makes a doc note conditional on deferring `implement`. m2:scope-03 keeps it, with holdout and scrub, as directly goal-serving. Both choose keep, but they disagree on whether preference pairs serve the stated goals or only a recorded decision.
- Reviewer verdicts: m1 and m2 returned NO-METRIC and m0 returned no verdict, although m0's summary leads with NO-METRIC and does the same traceability-only review.
