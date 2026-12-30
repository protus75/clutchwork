---
id: declined-box-001209-95c0b085
kind: declined
link: box-001209-95c0b085
reopen_after_days: 90
---
Two per-file Ruff ignores in pyproject.toml (lines 75-76) are left over. They name clutch/hostfiles.py and tests/**/test_hostfiles.py, and the merged retire-host-core-and-file-intake-hostfiles change retired that module. The retiring run reported them as outside its scope fence.

This is config cleanup and causes no harm at runtime. The two entries only ignore E501, and E501 is already ignored for the whole repository (`ignore = ["E501"]`, pyproject.toml line 69). A per-file ignore that matches no file does nothing in Ruff, so lint, format and Check give the same results whether or not the entries are there. Reopen if a leftover entry is shown to hide a real lint finding or to make a check fail.

- pyproject.toml:69 ignores E501 for the whole repository (owner decision 2026-11-21)
- pyproject.toml:75-76 per-file-ignores list only E501 for clutch/hostfiles.py and tests/**/test_hostfiles.py
- retire-host-core-and-file-intake-hostfiles is in the merged set
- message outcome is ok, with no failure reported

Message: box-001209-95c0b085
