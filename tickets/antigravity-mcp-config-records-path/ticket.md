---
state: confirmed
source: box:suggestion
priority: P1
kind: feature
agent_tier: medium
agent_effort: medium
---

## Depends on
none

## Context
- clutch/antigravity.py::mcp_config
- clutch/antigravity.py::install_plugin
- clutch/__main__.py::main
- clutch/mcp.py::ClutchMCPServer
- clutch/docs/host-antigravity.md

## Goal / Why
An engine started through `clutch_engine_start` sees the same provider binaries the operator's shell sees. Today the installed plugin's `mcp_config.json` carries only `command` and `args`. The MCP server therefore inherits whatever PATH the editor gave it. `serve.start_detached` and `providers.child_env` pass that PATH on to the engine, so provider preflight can exit with `executable not found: 'agy'`. `clutch host antigravity` should record the installing shell's PATH in the generated server entry as `env.PATH`, so the engine inherits it. No directory is hard-coded.

No neighbor evidence was available. The intended recording is install-time only, and `preflight-child-env` and `engine-serve-detach` deal with secrets and detaching, not PATH.

## Boundary contract
### Installed MCP server config
- disposition: extend
- owner: clutch/antigravity.py
- consumers: `clutch host antigravity` install in clutch/__main__.py, the plugin runtime that launches the MCP server, `doctor_finding` and `verify_plugin` readers of `mcp_config.json`
- observable change: `mcp_config(executable, path=...)` and `install_plugin(..., path=...)` add `"env": {"PATH": <path>}` to the server entry when a non-empty path is given. With no path the output is byte-identical to today's. The `antigravity` branch of `main` passes its own `PATH` environment value.
- compatibility: existing installs and callers that pass no path produce the same config; the portable bundle config is unchanged
- acceptance: unit test on generated JSON for the path, empty-path and absent-path cases, and through the public `main` entry point
- tests: tests/unit/test_antigravity_mcp_path.py
- post-merge source of truth: clutch/antigravity.py

## Scope in / Scope out
Scope in:
- Add an optional `path` parameter to `mcp_config` and `install_plugin` in clutch/antigravity.py. A non-empty value is written as `env.PATH`.
- In the `antigravity` branch of `main` in clutch/__main__.py, pass the install environment's `PATH` to `install_plugin`.
- Update the install section of clutch/docs/host-antigravity.md to say that install records the PATH of the installing shell. It must also say that re-running `clutch host antigravity` refreshes it.

Scope out:
- `portable_mcp_config`, hooks, `serve.py`, `mcp.py` and `providers.child_env` stay unchanged.
- No hard-coded directories such as `~/.local/bin`.
- Existing tests are not edited; callers that pass no path keep today's output.

## Scope fence
- clutch/antigravity.py
- clutch/__main__.py
- clutch/docs/host-antigravity.md
- tests/unit/test_antigravity_mcp_path.py

## Acceptance criteria
1. `./dev.py test tests/unit/test_antigravity_mcp_path.py` passes. It asserts that `mcp_config('x', path='/a:/b')['mcpServers']` entry has `env == {'PATH': '/a:/b'}`, not a missing `env` key.
2. The same test asserts that `mcp_config('x')` and `mcp_config('x', path='')` contain no `env` key, not `{'PATH': ''}`.
3. The same test installs through `install_plugin` with a fake filesystem and path `/a:/b`. It asserts that the written `mcp_config.json` parses to a server entry with `env.PATH == '/a:/b'`.
4. The same test calls `main(['host', 'antigravity', '--plugin-dir', <tmp_path>], env={'HOME': <tmp_path>, 'PATH': '/p:/q'})` and asserts that the written `mcp_config.json` has `env.PATH == '/p:/q'`, not the PATH of the test process.

## Verification
```
./dev.py test tests/unit/test_antigravity_mcp_path.py tests/unit/test_antigravity_plugin.py tests/integration/test_antigravity_plugin.py tests/unit/test_main_host_group.py
```

## Definition of rejected
A hard-coded PATH directory, a changed config for callers that pass no path, or a change outside the fence.

## Time budget
- expected: 15m
- stuck: 30m
