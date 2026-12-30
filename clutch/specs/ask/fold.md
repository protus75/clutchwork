# Fold settled plans into the workspace roadmap

1. Edit `<project>/docs/*.md` or `<workspace>/docs/*.md` with the user until
   the design is settled. Put deliverables in a Markdown table with columns
   `Project`, `Stem`, `Kind`, `P`, `Content` and `Depends on`. Use registered
   project slugs and keep each stem stable within its project.
2. Preview all related documents together with
   `clutch_roadmap_fold(paths=[...], dry_run=True)`. Replace the ellipsis
   with the plan paths. Check proposed inserts and updates against the
   source sections and review preserved merged and in-flight work.
3. Check each cross-project `Depends on` edge. For example, a client row
   that needs a server change names `server:add-endpoint`. Include only
   prerequisites that must merge first. Review `stale_plan_tickets` for
   revisions the changes would invalidate. Correct the plans and preview
   again if the proposed work or dependencies are wrong.
4. Apply the same inputs with `clutch_roadmap_fold(paths=[...], dry_run=False)`.
   Check the result and open `clutch_open_dashboard` to review the queue.
   Revisions marked `stale_plan` need refreshing before dispatch.

Treat `<workspace>/roadmap.md` as a rendered view. If someone edited it and
the service reports `needs_import`, review those edits and reconcile them
with `clutch_workspace_import(queue="roadmap")` before folding again.
