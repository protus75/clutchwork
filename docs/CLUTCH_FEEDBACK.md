# ClutchWork Feedback: Web Page & Web Set Review for the Document Agent

This living document records design proposals and host-project lessons from `chunkydragon` to fold back into the `clutch` repository (`docs/document-agent/plan.md`, roadmap rows 75–86: `doc-facet-registry`, `docset-manifest`, `isolated-readonly-call`, `doc-review-runner`, `doc-lenses-from-owner-prompts`, `doc-lens-automatable`) or file in ClutchWork's Suggestion Box.

Companion docs in this repository:
- Single-page review prompt: [WEB_PAGE_REVIEW_PROMPT.md](../editorial/WEB_PAGE_REVIEW_PROMPT.md)
- Multi-agent set review prompt: [WEB_SET_REVIEW_PROMPT.md](../editorial/WEB_SET_REVIEW_PROMPT.md)
- Governing site specs: [SEO_PLAN.md](SEO_PLAN.md) · [WATERMARK_AND_PROTECTION_PLAN.md](WATERMARK_AND_PROTECTION_PLAN.md) · [AGENTS.md](../AGENTS.md)

---

## 1. Proposal Summary

Add **Web Page Review** (single page) and **Web Set Review** (multi-page section/release bundle) as first-class host/built-in lenses in ClutchWork's planned Document Agent review pipeline.

`chunkydragon` already has an owner-authored 10-criterion web review standard (`editorial/WEB_PAGE_REVIEW_PROMPT.md`) and a 4-specialist set review workflow (`editorial/WEB_SET_REVIEW_PROMPT.md`). Folding these into ClutchWork's Document Agent tests four planned document-review primitives against a real host workload:
1. `doc-lenses-from-owner-prompts` — turning owner-written review prompts into structured, versioned review lenses.
2. `doc-lens-automatable` — cleanly splitting mechanical HTML/CSS/SVG/viewport checks out of LLM calls ("mechanical sandwich").
3. `docset-manifest` + `doc-facet-registry` — declaring multi-page sets with shared templates, governing policies, and **derived render artifacts** (built HTML, Light/Dark screenshots, DOM telemetry).
4. `doc-review-runner` + existing `clutch/panel.py` — running isolated read-only specialist lenses in parallel, combining with `findings_union`, and measuring unique catches per lens/model via the panel scorecard.

---

## 2. Lens Architecture: Single-Page vs. Set Review

### A. Single-Page Mode (`web-page-review`)
- **Source prompt:** `editorial/WEB_PAGE_REVIEW_PROMPT.md` (10 criteria).
- **Use case:** Fast pre-commit review of one daily report, interactive card, project article, or template change.
- **Execution:** Stage 0 deterministic checks -> either 1 composite lens (low-cost single call) or 4 parallel specialist lenses (for high-stakes templates/landing pages) -> structured verdict (`APPROVE` | `APPROVE WITH MINOR POLISH` | `REVISE`).

### B. Document-Set Mode (`web-set-review`)
- **Source prompt:** `editorial/WEB_SET_REVIEW_PROMPT.md`.
- **Use case:** Reviewing a coordinated page family (e.g., day hub + 10 daily report articles + 15 per-game umpire cards + `/daily/templates/*` + shared layouts/CSS) after individual pages pass basic review.
- **Four orthogonal isolated read-only lenses:**
  1. `web-ia-consistency` (Criteria 1, 4, 5, 8): cross-page visual grammar, hub/slate/detail link graph, clickable entity coverage, product vs. parent brand boundaries.
  2. `web-editorial-graphics` (Criteria 2, 6): 5-second comprehension, AI/internal-jargon leaks, graphics-over-prose ratio, raster framing, cross-page data/template parity.
  3. `web-responsive-ux` (Criteria 3, 7 + Light/Dark contrast): whitespace, above-the-fold rhythm, Light/Dark contrast, and 6-viewport desktop/tablet/mobile portrait & landscape layouts.
  4. `web-seo-protection` (Criteria 9, 10): cross-page SEO cannibalization, canonicals, JSON-LD, `noindex`, subtle SVG watermarking, zero CSS-hidden paywalls/cloaking, derived-data hygiene.
- **Combiner:** `findings_union` (safest-first verdict: `REVISE` > `APPROVE WITH MINOR POLISH` > `APPROVE`) with lens/member attribution and zero silent dropping of blockers.

---

## 3. Deterministic vs. Model-Judgment Split (`doc-lens-automatable`)

A key lesson from `chunkydragon` is that roughly half of web review checks are **100% deterministic** and should run in Stage 0 before any model call, passing compact structured facts to the isolated lenses:

| Check Area | Stage 0 Deterministic Check (Automatable) | Isolated Model Lens (Judgment) |
| --- | --- | --- |
| **URLs & Links (4, 5)** | Broken links (404), trailing-slash canonical parity vs. `editorial/article-urls.json`, private repo URLs, retired project names | Whether naturally clickable entities (umpires, matchups) are linked, redundant nav tiers, dead-end UX |
| **SEO Mechanics (9)** | Duplicate `<title>` / `description`, description length (140–155), `<h1>` count & heading order, `noindex` on templates/thin tags, canonical tag, JSON-LD presence | Query alignment of `<title>`/`<h1>`, topical cannibalization across dates/hubs, description quality |
| **Protection & Watermarks (10)** | `static/_headers` security/anti-framing directives, `Fungo · chunkydragon.com` string inside data `<svg>`, unlicensed CDN hosts (`mlbstatic`, `espncdn`), obvious CSS-hidden paywall classes | Visual non-overlap of watermark with axes/labels, subtle contrast quality, no subtle cloaking or raw-feed leakage |
| **Responsive & Layout (3, 7)** | Headless Playwright `scrollWidth <= innerWidth` across 6 viewports (`1440×900`, `1280×800`, `768×1024`, `1024×768`, `390×844`, `844×390`) in Light & Dark mode; screenshot capture | Visual rhythm, above-the-fold hierarchy, SVG text readability, toolbar wrapping polish, dark-mode contrast/halos |
| **Consistency, Prose & Branding (1, 2, 6, 8)** | Regex lint for banned internal tokens (`Wave 0/1/2`, `gold.agg_*`, `silver.*`, `"Visual Centerpiece:"`), cross-page headline/number parity assertions | 5-second comprehension, overly explanatory AI prose, sibling visual grammar drift, Fungo vs. ChunkyDragon art fit |

---

## 4. Required Extensions to Clutch Document Agent Primitives

Designing `web-page` / `web-set` review exposes three small contracts worth building into `docs/document-agent/plan.md` from the start (rather than bolting them on later):

### 4.1 Derived Render Artifacts in `doc-facet-registry` & `docset-manifest`
Standard document reviews operate on source Markdown/text files. Web pages cannot be reviewed credibly from Markdown alone — layout, CSS, inline SVG scaling, dark mode, and responsive wrapping only exist after rendering.
- **Needed capability:** Allow a facet or `docset-manifest` to declare a read-only **render/pre-check producer** (host command, e.g., Hugo build + Playwright capture into `.tmp/`) whose outputs (`built_html`, `screenshots[]` tagged with `{url, viewport, theme}`, and `mechanical_facts.json`) are content-hashed and attached as declared inputs to the isolated read-only model calls.
- **Invariant preserved:** Model calls remain strictly isolated and read-only; only the deterministic Stage 0 step builds/captures into scratch space before the manifest is frozen.

### 4.2 Stratified Sampling in `docset-manifest`
Generated sites have high-volume sibling sets (e.g., 15–30 per-game `umpire-cards` per day, hundreds per month).
- **Needed capability:** Let a `docset-manifest` distinguish:
  - `mechanical_scope`: 100% of matching pages (cheap, deterministic).
  - `model_scope.full`: 100% of unique templates, hubs, and report types.
  - `model_scope.sample`: deterministic bounded sample (e.g., 2–3 edge cases: max density, min density, median) of high-volume generated siblings, recorded explicitly in the manifest so review coverage is accounted for honestly.

### 4.3 Systemic Root-Cause Grouping in Finding Schema & `findings_union`
When a bug lives in `layouts/_default/daily-article.html` or `assets/css/custom.css`, flagging 12 identical per-page findings creates noisy rework.
- **Needed capability:** Support optional `scope: "systemic" | "page"`, `root_path` (shared layout/CSS/generator path), and `affected_count` on review findings so `findings_union` can collapse repeated page findings under one systemic fix while preserving per-page evidence and panel-member attribution.

---

## 5. Ready-to-File Clutch Suggestion Box Note

> **Title:** Add web-page and web-set review lenses (with rendered-artifact manifests) to Document Agent
>
> **Summary:** Extend the planned Document Agent (`docs/document-agent/plan.md`, rows 75–80) to support reviewing rendered web pages and multi-page site sets using ChunkyDragon's `WEB_PAGE_REVIEW_PROMPT.md` (single page) and `WEB_SET_REVIEW_PROMPT.md` (4 isolated specialist lenses + deterministic Stage 0 pre-pass) as concrete `doc-lenses-from-owner-prompts` and `doc-lens-automatable` test cases.
>
> **Key design asks before implementing rows 75–78:**
> 1. Allow `doc-facet-registry` / `docset-manifest` to attach hashed **derived render artifacts** (built HTML, Light/Dark multi-viewport screenshots, DOM overflow/metadata JSON) produced by a deterministic pre-step before isolated read-only model calls.
> 2. Allow `docset-manifest` to declare `100%` mechanical scope alongside stratified `full` + bounded deterministic `sample` model scopes for generated page families.
> 3. Support optional `scope` (`systemic` vs. `page`) and `root_path` fields on findings so `findings_union` can roll up shared template/CSS defects without dropping per-page evidence.
