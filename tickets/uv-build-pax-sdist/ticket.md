---
state: confirmed
source: human
priority: P2
kind: chore
---

## Depends on
- none

## Context
- pyproject.toml
- clutch/release.py::publish
- tests/unit/test_release_publish.py
- tests/integration/test_release_publish.py

## Goal / Why
Bump `uv_build` in `pyproject.toml` to `>=0.14.0,<0.15` so source distributions (`.tar.gz`) emit POSIX PAX/ustar tar headers instead of GNU tar headers, and guard `clutch release publish` so it refuses non-POSIX `.tar.gz` sdists before uploading to PyPI.

When `clutchwork 0.6.4` was uploaded to PyPI, PyPI warned that `clutchwork-0.6.4.tar.gz` contained GNU-style tar headers (`b"ustar  \x00"`) and that PyPI will require POSIX PAX format for newly uploaded source distributions. `uv_build 0.11.32` emitted GNU headers; `uv_build 0.14.0` emits POSIX PAX headers (`b"ustar\x0000"`, typeflag `b"x"`). Checking `.tar.gz` artifacts in `clutch/release.py::publish` prevents this repo and any host repo from uploading GNU-header sdists to PyPI.

## Boundary contract
### Release publish sdist validation (`clutch/release.py::publish`)
- disposition: extend
- owner: clutch/release.py
- consumers: `clutch/__main__.py` (`clutch release publish` and `clutch release ship`)
- observable change: Before uploading (and before returning artifacts when `release.publish` is `false`), `publish` inspects every `.tar.gz` artifact in `dist` via `fs.read_bytes(artifact)` and refuses with `Refusal` (naming the artifact and paved road to upgrade `uv` / `uv_build>=0.14.0` or configure PAX format) if its gzip-decompressed first 512-byte tar header does not carry the POSIX ustar/pax magic `b"ustar\x0000"` (or cannot be decompressed / is shorter than 512 bytes).
- compatibility: Valid POSIX ustar/pax `.tar.gz` sdists (such as those produced by `uv_build>=0.14.0` or Python `tarfile.PAX_FORMAT`) pass unchanged; GNU-header (`b"ustar  \x00"`), V7, or corrupt `.tar.gz` archives are refused before `uv publish` runs.
- acceptance: `release.publish` passes on a PAX `.tar.gz`, refuses on a GNU `.tar.gz` or corrupt `.tar.gz` without invoking `uv publish`, and `pyproject.toml` pins `uv_build>=0.14.0,<0.15`.
- tests: Unit tests in `tests/unit/test_release_pax_sdist.py`, updated fixtures in `tests/unit/test_release_publish.py` and `tests/integration/test_release_publish.py`, and build-backend pin test in `tests/integration/test_sdist_pax_format.py`.
- post-merge source of truth: `clutch/release.py`, `pyproject.toml`

## Scope in / Scope out
### Scope in
- Update `[build-system].requires` in `pyproject.toml` from `["uv_build>=0.11.32,<0.12"]` to `["uv_build>=0.14.0,<0.15"]`.
- In `clutch/release.py::publish`, after checking that `artifacts` is non-empty and before checking `config.release.publish` or calling `uv publish`, validate every `.tar.gz` artifact by reading its bytes through `fs.read_bytes(artifact)`, decompressing with `gzip`, and verifying that at least 512 bytes exist and `header[257:265] == b"ustar\x0000"`. Raise `Refusal` naming the artifact and paved road (`upgrade uv / uv_build (>=0.14.0) or configure the build backend for pax tar format, then retry clutch release publish`) on failure.
- Update `tests/unit/test_release_publish.py` so its fake `fs` supplies `read_bytes` returning an in-memory PAX-format `.tar.gz` (built with `tarfile.PAX_FORMAT`) for `.tar.gz` paths.
- Update `tests/integration/test_release_publish.py` so its fake `uv build` writes a valid minimal PAX-format `.tar.gz` (built with `tarfile.PAX_FORMAT`) for `host-0.4.0.tar.gz` instead of plain `"artifact"` text.
- Add `tests/unit/test_release_pax_sdist.py` testing `release.publish` with PAX-format `.tar.gz` (accepted), GNU-format `.tar.gz` (refused before `uv publish`), and corrupt/truncated `.tar.gz` (refused before `uv publish`).
- Add `tests/integration/test_sdist_pax_format.py` reading `pyproject.toml` via `Path(__file__)` and asserting `[build-system].requires` specifies `uv_build>=0.14.0,<0.15`.

### Scope out
- Running `uv build`, `clutch release bump`, or `clutch release publish` against PyPI.
- Modifying lockfiles, changelogs, plugin manifests, or any already-uploaded PyPI files.
- Switching build backends away from `uv_build`.

## Scope fence
- pyproject.toml
- clutch/release.py
- tests/unit/test_release_publish.py
- tests/integration/test_release_publish.py
- tests/unit/test_release_pax_sdist.py
- tests/integration/test_sdist_pax_format.py

## Acceptance criteria
1. `pyproject.toml` pins `[build-system].requires` to `["uv_build>=0.14.0,<0.15"]` rather than `uv_build>=0.11.32,<0.12`, checked by `./dev.py test tests/integration/test_sdist_pax_format.py`.
2. `clutch.release.publish` accepts a `.tar.gz` artifact built with `tarfile.PAX_FORMAT` (`header[257:265] == b"ustar\x0000"`) and proceeds to upload when `release.publish` is `True`, rather than rejecting valid PAX sdists, checked by `./dev.py test tests/unit/test_release_pax_sdist.py`.
3. `clutch.release.publish` raises `Refusal` mentioning the artifact name and PAX/upgrade paved road and never invokes `uv publish` when a `.tar.gz` artifact uses `tarfile.GNU_FORMAT` (`b"ustar  \x00"`) or is corrupt/non-gzip bytes, rather than uploading a non-PAX sdist, checked by `./dev.py test tests/unit/test_release_pax_sdist.py`.
4. Existing unit and integration release-publish suites pass with their updated PAX `.tar.gz` fixtures, checked by `./dev.py test tests/unit/test_release_publish.py tests/integration/test_release_publish.py`.

## Verification
```
./dev.py test tests/unit/test_release_pax_sdist.py tests/unit/test_release_publish.py tests/integration/test_release_publish.py tests/integration/test_sdist_pax_format.py
```

## Definition of rejected
- `clutch/release.py::publish` reads `.tar.gz` files directly from disk instead of through the injected `fs` seam (`fs.read_bytes`).
- `clutch/release.py::publish` uses a denylist (only rejecting `b"ustar  \x00"`) instead of requiring the POSIX ustar/pax magic `b"ustar\x0000"`.
- Any test in `tests/unit/test_release_pax_sdist.py` reads repo files or spawns a subprocess.

## Time budget
- expected: 8m
- stuck: 16m
