---
id: tombstone-box-001194-fc9a7d3d
kind: tombstone
link: declined-box-000598-4be912da
reopen_after_days: 30
---
The Check stage for uv-build-pax-sdist ended base_red. The whole parallel integration suite also failed on merge base b88f05a5, so the report asks for main to be fixed instead of the ticket. It names no failing test and includes no assertion, traceback or output. uv-build-pax-sdist has since merged.

This is the same kind of report that registry record declined-box-000598-4be912da already covers: a base_red integration-suite failure on the merge base with no failing test named and no output. Records tombstone-box-001172 through 001193 already link the same report from other tickets to that record. The originating ticket uv-build-pax-sdist is in the merged set, so this run is no longer blocked. Reopen if a report names a specific integration test that fails on main, with its assertion or traceback.

- message: class failure_report, stage check, outcome base_red, origin uv-build-pax-sdist, merge base b88f05a5, no failing test or output named
- decision registry: declined-box-000598-4be912da declines a base_red whole-integration-suite report that names no failing test
- decision registry: tombstone-box-001172-96b8d4e7 through tombstone-box-001193-2e1e8e1a link identical base_red integration-suite reports to declined-box-000598-4be912da
- merged stems: uv-build-pax-sdist is merged

Message: box-001194-fc9a7d3d
