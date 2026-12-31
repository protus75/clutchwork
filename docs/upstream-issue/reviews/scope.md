<!-- clutch:meta
schema: clutch.meta/1.0
kind: plan
purpose: Scope lens review of the upstream-issue plan, verdict TRIMMABLE with NO-METRIC flagged: proposes a minor cut of the footer search marker plus low-confidence shrinks, and gives the minimal plan for the clutch issue verb.
relates: [docs/upstream-issue/plan.md, docs/upstream-issue/reviews/buildability.md, clutch/docs_agent/review.py]
owner: engine
verified: efcedc13
hash: 3f1e1f4685e4078590a56d0d431d2556207b046559275705f0b0c584fda306c5
-->
# scope review of plan.md

Verdict: TRIMMABLE

Verdict: TRIMMABLE, with NO-METRIC flagged separately. The plan states a goal: a paved road for reporting critical clutch bugs upstream through a `clutch issue` verb, a CORE_TEMPLATE rule and docs (L12). It states an anti-goal: a low-volume tracker with nothing flowing from the box to GitHub (L14, L34). It states hard constraints: no token, no dependency, no remote mutation, and a person reviews and submits (L84). It caps the CORE_TEMPLATE byte budget (L22, L64, L105). None of these is a quantity the design minimizes or maximizes. L14 is a quality target and L22 is a cap. So NO-METRIC holds and leads. Ranking inversions and simplifications against a metric is not possible until one is stated. Only one cluster has more than one reviewer: the `Filed with clutch issue` footer marker (L78), 2/3. Its own justification sits next to it ('the owner can search on'), and both cutting reviewers saw it. So it is not a findability case. It survives as a minor trim whose disposition keeps every stated goal: the `[critical:<class>]` prefix at L75 still sorts the tracker. The third reviewer explicitly kept the marker and would cut Python/OS instead, which is a value disagreement for the owner. No 3/3 cluster of an untraceable feature exists, so the plan is not GOLD-PLATED. The redaction at L79 guards the named `secret-leak` class on a public tracker (L47, L93) and is correctly not a finding. Minimal plan, in order: (0) agent capture of facts 2 and 3 (L129-L130), and fact 1 as a single conservative-length check rather than a sweep (L126-L128); (1) the one ticket `upstream-issue-verb` (L137). That ticket holds: the verb with a required `--class` from a closed vocabulary of the five classes plus `process-gap` (L44-L50, L164); a required non-empty `--body`; the `[critical:<class>]` title prefix; the link built from `Project-URL: Repository` metadata; a version/Python/OS footer; redaction at the write seam; the length refusal; no lock or writes. The same change carries the CORE_TEMPLATE sentence (L99-L107) and the docs rows (L111-L114). Everything else keeps the disposition of its cluster or tail entry. The `conduct-files-parity` ordering (L139) is optional on the plan's own byte arithmetic. The extension command, `dev.py issue`, issue templates and inbound automation stay out, as the plan already decides (L116-L122, L165-L169). All three reviewers noted two consistency defects, outside scope lens and not cut findings. L58 names the verb `clutch box issue` but L71 names it `clutch issue`. `process-gap` was added at L42 and L164, but the synopsis (L71) and refusal text (L74) still list only five classes and say 'only critical bugs'.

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

- [1] **Blocking** L12-L14 — Convergence 1/3, ranked first because it is a document defect that gates the ranking tier. Verified: L12-L14 give a goal and a volume anti-goal, L22/L64/L105 give a byte cap, and L89's 'to save one click' is a side comparison. Nothing is named as the quantity the design minimizes or maximizes. Disagreement: m1 read the low-volume tracker (L14, L34) as the metric, and m2 read the CORE_TEMPLATE byte budget (L22, L64, L105) as the metric. One is a quality target and the other a cap, so neither ranks features against each other. Rankings by m1 and m2 that assume a metric (the m1:scope-02 simplification) are therefore unanchored. — Add one sentence after L14 naming what the design minimizes, for example 'operator steps from noticing a critical clutch bug to a submitted issue, with zero non-critical issues filed upstream'. Then rerun the ranking tier (inversions, merge/hardcode/flatten simplifications) against it.
- [2] L75-L80 — Convergence 2/3 (m0, m1). Class: redundant capability / gold-plating. Feature: the footer line `Filed with clutch issue` 'which the owner can search on' (L78), next to the `[critical:<class>]` title prefix that already lets the owner sort the tracker (L75). Steelman (both reviewers, re-verified): the justification sits at L78 itself. Only the footer proves the verb built the body, since a person can hand-type the prefix, and the verb 'owns the body shape' (L167). Inbound triage is manual (L166), so a search string has some use. Loss if cut: the owner cannot tell verb-built bodies from hand-filed ones. The cut also saves a few characters against the length-limited link (L80). Goals survive: class sorting, reproduction evidence and human review stay intact. Disposition: Cut (minor). Disagreement: m2 explicitly kept the marker as justified by L78 and proposed cutting Python/OS instead (m2:S1, low-confidence tail). That is a divergent value judgment about what the footer is for, and the owner should settle it. — Edit L78 to drop 'and the line `Filed with clutch issue`, which the owner can search on'. Keep clutch version, Python version and OS, and rely on the L75 prefix for sorting. If the owner sides with m2, keep the marker and record why at L78.

## Findability


## Low confidence

- [1] L126-L128 — Single reviewer (m0). Feature: the agent capture sweeps prefilled `issues/new` links of increasing body length in a headless browser (L126) to find GitHub's limit, which L128 then uses 'with margin'. Steelman (verified): 'Read before write' (L126). Silent truncation would lose defect evidence. Fact 2 (L129) needs a browser load anyway. Loss if shrunk: the limit may sit below GitHub's real ceiling and refuse some valid long bodies. The L80 paved road ('quote only the lines that show the defect') and the privacy aim (L93) absorb that loss. Disposition: Shrink. — Edit L126 and L128 to probe one link at a conservative fixed length and confirm it renders untruncated. Use that length as the L80 refusal limit, and confirm fact 2 with the same load.
- [1] L112 — Single reviewer (m0). Feature: the host-running.md section restates 'the critical classes' (L112), although L105 says the rule points at the verb because `clutch issue --help` and its refusal carry the list. Verified drift risk: `process-gap` was added at L164 while L71 and L74 still show five classes. Steelman: operators read the guide before running anything, and 'Docs follow commands' wants the guide current. Loss: a guide reader must run `--help` to see the classes. Disposition: Shrink. Keep the channel table, the body guidance and the review-then-submit step. — Edit L112 to replace 'the critical classes' with a pointer to `clutch issue --help` for the closed class list.
- [1] L136-L141 — Single reviewer (m1). Feature: the mandatory `Runs before: conduct-files-parity` ordering (L139, L22), which exists only to free 36 template bytes. Verified arithmetic: 352 spare - 264 = 88, and 88 - 9 for `graphics-kind` leaves 79 bytes without the 36 saved, so the rule fits either way. Steelman: L22 names a shared budget, and the ordering adds headroom against estimate error ('about 264'). Loss: 36 bytes less headroom if the order flips. The cap test at `test_hostfiles.py:33` still guards the budget. Disposition: Flatten (drop the ordering). Status (L18-L22) says the ticket already merged, so the ordering is historical. The NO-METRIC lead also leaves this simplification unanchored. — Drop the mandatory ordering at L139 and its rationale clause at L22. Keep the byte ledger, the cap test and the single ticket (L137-L141).
- [1] L78 — Single reviewer (m2). Feature: the footer's Python version and OS (L78) go into every public report. Steelman (m2's own, verified): L93's 'minimum host detail needed to reproduce' and L112's body guidance. Environment data saves a follow-up round when a defect depends on the runtime. Loss: uniform environment data and occasional extra questions from the owner. Disposition: Shrink, making Python/OS conditional. This conflicts with the 2/3 footer-marker cluster, which keeps Python/OS and cuts the marker. Kept here rather than dropped because it carries a fact basis beyond the opinion. — Shrink the L78 footer to clutch version and the filing marker. Add to the L112 body guidance: include Python version or OS when the defect needs them to reproduce.

## Dropped findings


## Disagreements

- Metric: m0 found none (NO-METRIC), m1 named the low-volume actionable tracker (L14, L34) as the metric, and m2 named the CORE_TEMPLATE byte budget (L22, L64, L105). The synthesizer sides with m0: L14 is a quality target and L22 a cap, and neither ranks features. The owner should state the metric explicitly.
- Footer contents (L78): m0 and m1 would cut the `Filed with clutch issue` marker and keep version/Python/OS. m2 holds the marker justified by L78's search rationale and would instead make Python/OS conditional. The reviewers disagree about what the footer is for: provenance for the owner versus reproduction data. The owner should decide.
- Verdict: m1 and m2 returned TRIMMABLE. m0 returned no scope verdict and led with NO-METRIC, calling the document otherwise lean. The synthesis returns TRIMMABLE with NO-METRIC flagged as a blocking cluster.
