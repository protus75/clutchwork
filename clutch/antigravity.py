"""Install the Antigravity plugin and inspect its MCP configuration."""

import json
import os
import shlex
import shutil
import sys
from collections.abc import Callable, Mapping
from importlib.metadata import version
from pathlib import Path

from clutch.seams import FileSystem, LocalFileSystem

HOOK_NAME = "clutch-active-repo"
HOOK_TIMEOUT = 5

PLUGIN_NAME = "clutchwork"
DISPLAY_NAME = "ClutchWork"
AUTHOR = "ClutchWork"
HOMEPAGE_URL = "https://github.com/protus75/clutchwork"
REPOSITORY_URL = "https://github.com/protus75/clutchwork"
MCP_SERVER_NAME = "clutchwork"
MCP_ARGS = ("-m", "clutch", "mcp", "serve")
PORTABLE_MCP_COMMAND = "uvx"
PORTABLE_MCP_ARGS = ("--from", "clutchwork", "clutch", "mcp", "serve")
VALID_MCP_ARGS = frozenset({MCP_ARGS, PORTABLE_MCP_ARGS})
DEFAULT_LOGO_PATH = Path(__file__).parent / "assets" / "logo.png"
SUGGESTED_PROMPTS = ["Open the ClutchWork dashboard", "Supervise the Clutch queue (drain-loop)", "Run docs/roadmap.md unattended with serve"]


PLUGIN_RULES = """# ClutchWork workflow

For registered ClutchWork repositories, do not edit code directly on `main` unless explicitly told to edit `main` inline.
Load `clutchwork` MCP tools before making repository changes.
Update design docs in `docs/` and call `clutch_roadmap_fold`, or queue ad-hoc work with `clutch_impromptu_add`.
Use `clutch_open_dashboard` to review queue state.
"""


def _skill(name, description, kind, tools):
    return f'''---
name: {name}
description: {description}
---

Call `clutch_prompt` with kind: "{kind}" to obtain the canonical spec and follow it.
Bind the spec's tools to {tools}.
'''


SKILLS = {
    "clutch-drain-loop": _skill("clutch-drain-loop", "Supervise the Clutch queue.", "drain-loop", "`clutch_wait_event` and `clutch_open_dashboard`"),
    "clutch-plan-drain": _skill("clutch-plan-drain", "Plan tickets and supervise a drain.", "plan-ticket-drain", "`invoke_subagent`, `clutch_wait_event`, and `clutch_open_dashboard`"),
    "clutch-plan-serve": _skill("clutch-plan-serve", "Plan tickets and supervise serve.", "plan-ticket-serve", "`invoke_subagent`, `clutch_wait_event`, and `clutch_open_dashboard`"),
}


def default_plugin_dir(env: Mapping[str, str] | None = None) -> Path | None:
    home = ((os.environ if env is None else env).get("HOME") or "").strip()
    return Path(home) / ".gemini" / "config" / "plugins" / PLUGIN_NAME if home else None


def plugin_manifest(version_str: str | None = None) -> dict[str, object]:
    return {
        "name": PLUGIN_NAME,
        "displayName": DISPLAY_NAME,
        "description": "Supervise ClutchWork tickets and engines.",
        "version": version_str if version_str is not None else version("clutchwork"),
        "author": AUTHOR,
        "homepage": HOMEPAGE_URL,
        "repository": REPOSITORY_URL,
        "logo": "assets/logo.png",
        "suggestedPrompts": SUGGESTED_PROMPTS,
    }


def mcp_config(executable: str | Path | None = None, *, path: str | None = None) -> dict[str, object]:
    server = {"command": str(executable or sys.executable), "args": list(MCP_ARGS)}
    if path:
        server["env"] = {"PATH": path}
    return {"mcpServers": {MCP_SERVER_NAME: server}}


def portable_mcp_config() -> dict[str, object]:
    return {"mcpServers": {MCP_SERVER_NAME: {"command": PORTABLE_MCP_COMMAND, "args": list(PORTABLE_MCP_ARGS)}}}


def hooks_config(executable=None):
    command = shlex.quote(str(executable or sys.executable)) + " -m clutch mcp hook-repo"
    return {HOOK_NAME: {event: [{"type": "command", "command": command, "timeout": HOOK_TIMEOUT}] for event in ("SessionStart", "PreInvocation")}}


def portable_hooks_config():
    return {HOOK_NAME: {event: [{"type": "command", "command": "uvx --from clutchwork clutch mcp hook-repo", "timeout": HOOK_TIMEOUT}] for event in ("SessionStart", "PreInvocation")}}


def portable_bundle_files(*, version_str: str | None = None, logo_bytes: bytes) -> dict[str, bytes]:
    return {
        "plugin.json": (json.dumps(plugin_manifest(version_str=version_str), indent=2) + "\n").encode(),
        "mcp_config.json": (json.dumps(portable_mcp_config(), indent=2) + "\n").encode(),
        "hooks.json": (json.dumps(portable_hooks_config(), indent=2) + "\n").encode(),
        "assets/logo.png": logo_bytes,
        "rules/AGENTS.md": PLUGIN_RULES.encode(),
        **{f"skills/{name}/SKILL.md": text.encode() for name, text in SKILLS.items()},
    }


def install_plugin(
    *,
    plugin_dir: Path,
    fs: FileSystem,
    executable: str | Path | None = None,
    logo_bytes: bytes | None = None,
    logo_path: Path = DEFAULT_LOGO_PATH,
    version_str: str | None = None,
    path: str | None = None,
) -> list[Path]:
    files = {
        plugin_dir / "plugin.json": (json.dumps(plugin_manifest(version_str), indent=2) + "\n").encode(),
        plugin_dir / "mcp_config.json": (json.dumps(mcp_config(executable, path=path), indent=2) + "\n").encode(),
        plugin_dir / "hooks.json": (json.dumps(hooks_config(executable), indent=2) + "\n").encode(),
        plugin_dir / "assets/logo.png": fs.read_bytes(logo_path) if logo_bytes is None else logo_bytes,
        plugin_dir / "rules/AGENTS.md": PLUGIN_RULES.encode(),
        **{plugin_dir / "skills" / name / "SKILL.md": text.encode() for name, text in SKILLS.items()},
    }
    for path, data in files.items():
        fs.write(path, data)
    return sorted(files)


def install_workspace_skills(*, repo: Path, fs: FileSystem) -> list[Path]:
    files = {repo / ".agents/skills" / name / "SKILL.md": text.encode() for name, text in SKILLS.items()}
    for path, data in files.items():
        fs.write(path, data)
    return sorted(files)


def _executable_exists(command: str) -> bool:
    if os.sep in command or (os.altsep and os.altsep in command):
        return Path(command).is_file() and os.access(command, os.X_OK)
    return shutil.which(command) is not None


def doctor_finding(plugin_dir: Path | None, *, fs: FileSystem | None = None, dir_exists: Callable[[Path], bool] | None = None, executable_exists: Callable[[str], bool] | None = None) -> str | None:
    if plugin_dir is None or not (dir_exists or Path.is_dir)(plugin_dir):
        return None
    fs = fs or LocalFileSystem()
    try:
        config = json.loads(fs.read_bytes(plugin_dir / "mcp_config.json"))
        server = config["mcpServers"][MCP_SERVER_NAME]
        command = server["command"]
        if isinstance(command, str) and command.strip() and isinstance(server["args"], list) and tuple(server["args"]) in VALID_MCP_ARGS and (executable_exists or _executable_exists)(command):
            return None
    except OSError, ValueError, UnicodeDecodeError, KeyError, TypeError:
        pass
    return "Antigravity MCP configuration is missing or drifted; run `clutch host antigravity`"


def verify_plugin(plugin_dir: Path, *, fs: FileSystem, dir_exists=None, executable_exists=None) -> list[str]:
    findings = []
    try:
        manifest = json.loads(fs.read_bytes(plugin_dir / "plugin.json"))
        if not (
            isinstance(manifest, dict)
            and manifest.get("name") == PLUGIN_NAME
            and isinstance(manifest.get("version"), str)
            and manifest["version"].strip()
            and manifest.get("logo") == "assets/logo.png"
            and isinstance(manifest.get("suggestedPrompts"), list)
            and manifest["suggestedPrompts"]
        ):
            raise ValueError("invalid manifest")
    except OSError, ValueError, UnicodeDecodeError:
        findings.append("plugin.json is missing or invalid")
    try:
        hooks = json.loads(fs.read_bytes(plugin_dir / "hooks.json"))
        handlers = hooks[HOOK_NAME]
        for event in ("SessionStart", "PreInvocation"):
            entries = handlers[event]
            if (
                not isinstance(entries, list)
                or not entries
                or not all(isinstance(h, dict) and h.get("type") == "command" and isinstance(h.get("command"), str) and "mcp hook-repo" in h["command"] for h in entries)
            ):
                raise ValueError("invalid handlers")
    except OSError, ValueError, UnicodeDecodeError, KeyError, TypeError:
        findings.append("hooks.json is missing or invalid")
    finding = doctor_finding(plugin_dir, fs=fs, dir_exists=dir_exists, executable_exists=executable_exists)
    if finding:
        findings.append(finding)
    elif not (dir_exists or Path.is_dir)(plugin_dir):
        findings.append("plugin directory is missing")
    for path in [plugin_dir / "assets/logo.png", plugin_dir / "rules/AGENTS.md", *(plugin_dir / "skills" / name / "SKILL.md" for name in SKILLS)]:
        try:
            if not fs.read_bytes(path):
                raise ValueError("empty")
        except OSError, ValueError:
            findings.append(f"{path} is missing or empty")
    return findings
