<!-- clutch:meta
schema: clutch.meta/1.0
kind: plan
purpose: Scope lens review of the gemini-graphics-refactor plan, verdict TRIMMABLE with NO-METRIC flagged: proposes cutting embedding presence, SIFT, interim judge sampling and duplicated requisition snags, and gives a minimal ticket order.
relates: [docs/gemini-graphics-refactor/plan.md, docs/gemini-graphics-refactor/reviews/buildability.md, clutch/docs_agent/review.py]
owner: engine
verified: efcedc13
hash: f0155d59b8ef6a68875a45885bd1f522e9dabe8438244adadd04cbda568ba135
-->
# scope review of plan.md

Verdict: TRIMMABLE

Verdict: TRIMMABLE, with NO-METRIC flagged separately (one reviewer, and disputed). Goals (L12): add Gemini CLI as a fourth provider for multi-image generation and editing. Add a `graphics` kind with `command` and `generate` modes, graded in three layers: deterministic checks, a vision-model judge, and best-of-N selection where only undecidable cases park. The owner's decisions (L316-L326) fix the scope: AI-generated images, the `kinds:` filter built now, the judge decides, three-layer grading and two extras. Exclusions: Vertex AI auth (L60), any browser dependency in the engine (L197), any new core dependency (L236) and an always-hold (L253). Metric status: the document names no quantity it minimizes or maximizes. The 0.85 agreement figure (L261) gates GO, and 'near four model calls' (L314) is a cap. m0 flags NO-METRIC as blocking. m1 reads the 0.85 floor as the objective, and m2 reads call cost as the target. That disagreement is the lead cluster. Re-running the steelman search, no feature cluster reaches 3/3. Four clusters reach 2/3 and survive, and each disposition preserves the stated goals, so the verdict is TRIMMABLE, not GOLD-PLATED. Status (L14-L16) says Part A and rows 49-55 have merged, so each cut or deferral below removes or freezes shipped surface. MINIMAL PLAN, in order: (1) A0 facts 7-9 plus A1 `gemini-provider`, already merged. (2) B1 `graphics-kind`, after `closed-sets-single-owner`. (3) B3 `route-kinds-filter` with the doctor/lint independence check. (4) B2 `graphics-render-check`. (5) B4 `image-quality-gate` without SIFT, and without embedding presence and `images-embed` if the owner revisits decision 18. (6) B5 `visual-review-surface` with one judge call per survivor and no local majority. (7) B7 `visual-review-baseline` recording GO at 0.85; this is the step that now gates every graphics ticket (L16, L261). (8) B6 `image-candidates-select`, with its release mechanism (open decision 4) settled. Outside this plan, each feature takes its cluster's disposition. Side note, from m0's summary and not a finding: L301 says B6 builds the `visual_undecided` release, while L326 says no option exists yet.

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

- [1] **Blocking** L10-L12 — Untraceable ranking basis (1/3, kept because NO-METRIC leads and reviewers disagreed). The intro, Roadmap and Risks state goals and guards but no optimization metric. L314 caps cost at 'near four model calls' and L261 sets a 0.85 GO floor. Both are constraints, not quantities the plan minimizes or maximizes. Without a metric, features cannot be ranked against each other. Steelman: the owner decisions at L320 serve as a yardstick for scope. Loss if fixed: none, because the fix is one sentence. Verification: the document contains no sentence naming an objective. m1's and m2's readings are inferences from constraints. — Add one line under the intro naming the metric, for example 'minimize parked graphics tickets per accepted artifact at no more than N model calls per ticket'. Then rerun the ranking tier.
- [2] L232-L236 — Embedding presence (2/3: m0, m2). The `presence: embedding` option is CLIP/DINO via open_clip and torch, with the `images-embed` extra. It traces to no goal beyond detecting an ignored input, and the ORB default already does that. No section names an input class where keypoints fail. Its cost: a ticket option, a separate extra, a torch wheel probe in A0 fact 9 (L99), a missing-dependency road (L236) and a Risks bullet (L311). Steelman: L311 limits the install cost, and owner decision 18 at L320 chose two extras. Loss: restyled inserts with few keypoints lose a semantic score. The judge's identity and position rows (L242) still cover presence. Disposition: defer until B7 shows keypoints fail to separate the labels. Disagreement: m1 treats embedding as owner-approved and keeps it. — Ask the owner to revisit decision 18. If revised, remove `presence: embedding`, `images-embed`, the fact-9 torch/open_clip clause and the L311 bullet. Re-add them in a named ticket once B7 shows keypoint presence failing.
- [2] L232 — SIFT alternative (2/3: m0, m1). 'ORB (default) or SIFT' adds a second keypoint matcher that no criterion, risk or calibration step selects. It shares OpenCV, so its dependency cost is low. It still adds a scoring path whose thresholds B7 must validate before the scores inform ranking (L250). Steelman search: nothing in the document selects SIFT. Loss: hosts lose a more scale-robust matcher, while B7 can tune the ORB floor instead. Disposition: shrink. — Change B4's presence row to ORB keypoint matches only. Reconsider SIFT if B7 fixtures show a failure that needs another matcher.
- [2] L244-L245 — Interim judge sampling (2/3: m0, m2). `graphics.judge_samples` (1-3, default 1) and its per-row majority with ties as `unsure` are a stopgap. L20 says B5 moves onto the stage-panels `majority-verdict` combiner in 0.5.0 and carries its own majority until then. That is a planned second majority implementation, against the no-dual-path stance. At the default it costs the same as one call. Steelman: temperature 0 may be unavailable (A0 fact 8, L98), and sampling damps judge noise. Loss: no variance averaging in 0.4.0, but `unsure` still parks (L252) and the GO floor still guards acceptance (L261). Disposition: hardcode one call and defer sampling to the shared combiner. Disagreement: m0 classes this as untraceable premature generality, and m2 as a cost-ranked simplification. — Hardcode one judge call per survivor in B5. Delete the interim majority and the L20 sentence that describes it. Add `judge_samples` on the stage-panels combiner when that plan lands.
- [2] L264-L270 — Duplicated requisition snags (2/3: m0, m1). Two requirements are already enforced mechanically. Judge independence sits in `doctor` and lint (L220). The 'generate mode names an input or a prompt' rule sits in B1 lint (L189). The B8 requisition block repeats both in an LLM prompt (L267). Steelman: Risks (L312) name self-grading as a failure, so the guard stays, but only once, in code. Loss: one fewer chance to flag structural errors. Deterministic enforcement remains, and the reviewer still snags criteria that need taste or intent. Disposition: merge. Scope disagreement: m0 would remove only the route clause, and m1 would remove both clauses. — Delete the same-model clause (and, per m1, the missing-input-and-prompt clause) from the `requisition_review.md` graphics block. Keep the decidable-from-the-image check.

## Findability


## Low confidence

- [1] L234 — Single reviewer (m0). Per-ticket threshold tightening needs a new criterion grammar, settled by an AI design panel before B1 (open decision 1, L322). Yet the defaults it overrides are uncalibrated guesses (L257, L313). Partly COUPLED: masked-region SSIM still needs a declarable insert region (L187, L231). — B1 ships only the region declaration needed for masking. Move threshold overrides and open decision 1 to after B7 records GO.
- [1] L181-L184 — Single reviewer (m0). The per-ticket `candidates:` range of 1-5 comes ahead of evidence: open decision 2 (L323) defers review of the default to the first ten tickets. Steelman: the maximum of 5 bounds cost (L314), and the margin rule handles one survivor (L251). Best-of-N survives at a fixed N=3. — Fix N=3 in the engine, remove the `candidates:` bullet from `## Render`, and revisit it under open decision 2.

## Dropped findings

- m0:S7 — Single-reviewer finding labeled opinion ('Opinion: wait for open decision 4'). Verification also finds a consumer: L252 attaches the side-by-side and heatmap to every park, and every ticket parks until GO (L16).
- m2:S3 — Single-reviewer finding labeled opinion. It proposes no change: it retains the B6/B7 coupling, which L304 already states.

## Disagreements

- Metric: m0 finds none and flags NO-METRIC as blocking. m1 treats the 0.85 agreement floor (L261) as the measurable objective. m2 treats low model-call cost (L314, L323) as the target and notes that the defaults give six calls, not four, when all three candidates survive. The owner should state the metric.
- Embedding presence: m0 and m2 would defer or remove it and the `images-embed` extra. m1 calls it 'explicitly approved' under owner decision 18 (L320) and keeps it. Cutting it requires the owner to revisit that decision.
- Judge sampling: m0 classes it as untraceable premature generality with a dual-path concern (L20). m2 ranks it as a cost simplification that is neutral at the default.
- Requisition merge scope: m0 removes only the same-model route snag. m1 also removes the missing-input-and-prompt snag.
