---
id: tombstone-box-001249-1676a5fc
kind: tombstone
link: declined-box-001238-eb3b644f
reopen_after_days: 30
reason_code: already-covered
---
The training-gdrive-backup change added an explicit Google Drive backup of training data. The planning document docs/training-data/plan.md (line 123), now inside a docset, still says Clutch never uploads training data, so that sentence is out of date. The run that reported it was an Implement run that ended ok.

This is the same stale sentence about Clutch never uploading training data that registry record declined-box-001238-eb3b644f already covers. That record was filed when the document lived at docs/training-data-plan.md, and tombstone-box-001245-0d1c51d5 linked a repeat of it there. The plans-into-docsets change moved the file to docs/training-data/plan.md, but the defect is the same: out-of-date wording in a forward-looking plan document, with no wrong runtime behavior. Reopen if the stale sentence leads an agent or operator into wrong behavior, for example a ticket refusing or removing the Drive backup because of it.

- Message: docs/training-data/plan.md:123 still says Clutch never uploads training data, which explicit Google Drive backups now contradict; origin training-gdrive-backup, Implement outcome ok.
- declined-box-001238-eb3b644f: after training-gdrive-backup merged, docs/training-data-plan.md still says Clutch never uploads training data.
- tombstone-box-001245-0d1c51d5 already linked a repeat of the same finding to declined-box-001238-eb3b644f.
- plans-into-docsets is merged, which explains the path change from docs/training-data-plan.md to docs/training-data/plan.md.
- training-gdrive-backup is in the merged set.

Message: box-001249-1676a5fc
