---
facet: review/web-set
version: "1.0"
summary: Combine four specialist reviews of a rendered page family.
aliases: []
applies_to: [review]
source: docs/CLUTCH_FEEDBACK.md
params: {SET_PATH: document}
stages:
  - {role: web_ia_consistency, count: 1, isolated: true, sees: [document]}
  - {role: web_editorial_graphics, count: 1, isolated: true, sees: [document]}
  - {role: web_responsive_ux, count: 1, isolated: true, sees: [document]}
  - {role: web_seo_protection, count: 1, isolated: true, sees: [document]}
  - {role: synthesis, count: 1, isolated: true, sees: [document, stage.0, stage.1, stage.2, stage.3]}
verdicts: [REVISE, APPROVE WITH MINOR POLISH, APPROVE]
---

## Role: web_ia_consistency

Review <SET_PATH> across pages and shared layouts. Use attached built HTML, screenshots and mechanical facts as read-only evidence. Cite viewport, theme and page where relevant. Identify gaps in coverage and never assume an unseen render passed.

Check (1) visual grammar, (4) hub, slate and detail navigation and canonical links, (5) clickable entity coverage and dead ends, and (8) product versus parent branding.

## Schema: web_ia_consistency

Return PanelistReply with verdict and coverage summary. Use stable defect code, document location, page path, evidence in message and fix in paved_road. Use scope "page" for a local symptom and give root_path when traced to shared code. Use scope "systemic" with root_path and positive affected_count for a verified shared defect.

## Role: web_editorial_graphics

Review <SET_PATH> across pages and shared layouts. Use attached built HTML, screenshots and mechanical facts as read-only evidence. Cite viewport, theme and page where relevant. Identify gaps in coverage and never assume an unseen render passed.

Check (2) five-second comprehension, AI filler and internal jargon, and (6) graphics versus prose, raster framing and parity of numbers and headlines with supplied templates and siblings.

## Schema: web_editorial_graphics

Return PanelistReply with verdict and coverage summary. Use stable defect code, document location, page path, evidence in message and fix in paved_road. Use scope "page" for a local symptom and give root_path when traced to shared code. Use scope "systemic" with root_path and positive affected_count for a verified shared defect.

## Role: web_responsive_ux

Review <SET_PATH> across pages and shared layouts. Use attached built HTML, screenshots and mechanical facts as read-only evidence. Cite viewport, theme and page where relevant. Identify gaps in coverage and never assume an unseen render passed.

Check (3) whitespace and above-the-fold hierarchy and (7) overflow, wrapping, SVG readability and contrast in light and dark at 1440×900, 1280×800, 768×1024, 1024×768, 390×844 and 844×390.

## Schema: web_responsive_ux

Return PanelistReply with verdict and coverage summary. Use stable defect code, document location, page path, evidence in message and fix in paved_road. Use scope "page" for a local symptom and give root_path when traced to shared code. Use scope "systemic" with root_path and positive affected_count for a verified shared defect.

## Role: web_seo_protection

Review <SET_PATH> across pages and shared layouts. Use attached built HTML, screenshots and mechanical facts as read-only evidence. Cite viewport, theme and page where relevant. Identify gaps in coverage and never assume an unseen render passed.

Check (9) search intent, cannibalization, titles, descriptions, headings, canonicals, JSON-LD and noindex, and (10) framing protections, subtle non-overlapping SVG watermarks, asset licensing, CSS-hidden paywalls, cloaking and raw feed leaks.

## Schema: web_seo_protection

Return PanelistReply with verdict and coverage summary. Use stable defect code, document location, page path, evidence in message and fix in paved_road. Use scope "page" for a local symptom and give root_path when traced to shared code. Use scope "systemic" with root_path and positive affected_count for a verified shared defect.

## Role: synthesis

Verify all four specialist reports against <SET_PATH> and its renders. Use panel-union.json to group repeated symptoms by code and root_path. Retain page evidence and specialist attribution. Keep every blocker and choose the safest verdict in manifest order.

## Schema: synthesis

Return SynthesisReply. Cluster by finding_ids from member files. Carry scope, root_path and systemic affected_count from the union. Mark blockers blocking, explain disagreements and justify each drop.
