---
trigger: revise
version: "1.0"
summary: Fold settled plan edits into the workspace roadmap on explicit request.
aliases: [fold]
dimensions: []
applies_to: [doc_fold]
---

Compare added, revised and deleted sections in the requested project and workspace docs with their recorded hashes. Map each deliverable to a ticket-sized row in its owning Project. Record the source path, heading and hash in `doc_provenance`. Use `project:stem` in Depends on for prerequisites from another project. Preserve stable row numbers and leave merged and in-flight work untouched. Flag affected authored, unrun tickets for review even when their source heading disappears.
