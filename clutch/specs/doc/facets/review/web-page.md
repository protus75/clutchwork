---
facet: review/web-page
version: "1.0"
summary: Review a rendered page against ten criteria.
aliases: []
applies_to: [review]
source: docs/CLUTCH_FEEDBACK.md
params: {PAGE_PATH: document}
stages:
  - {role: page_review, count: 1, isolated: true, sees: [document]}
verdicts: [REVISE, APPROVE WITH MINOR POLISH, APPROVE]
---

## Role: page_review

Review <PAGE_PATH> in one pass. Use attached built HTML, screenshots and mechanical facts as read-only evidence. Cite viewport, theme and page where relevant. Identify gaps in coverage and never assume an unseen render passed.

Check (1) visual grammar, (4) hub, slate and detail navigation and canonical links, (5) clickable entity coverage and dead ends, and (8) product versus parent branding.

Check (2) five-second comprehension, AI filler and internal jargon, and (6) graphics versus prose, raster framing and parity of numbers and headlines with supplied templates and siblings.

Check (3) whitespace and above-the-fold hierarchy and (7) overflow, wrapping, SVG readability and contrast in light and dark at 1440×900, 1280×800, 768×1024, 1024×768, 390×844 and 844×390.

Check (9) search intent, cannibalization, titles, descriptions, headings, canonicals, JSON-LD and noindex, and (10) framing protections, subtle non-overlapping SVG watermarks, asset licensing, CSS-hidden paywalls, cloaking and raw feed leaks.

## Schema: page_review

Return PanelistReply with verdict and coverage summary. Use stable defect code, document location, page path, evidence in message and fix in paved_road. Use scope "page" for a local symptom and give root_path when traced to shared code. Use scope "systemic" with root_path and positive affected_count for a verified shared defect.
