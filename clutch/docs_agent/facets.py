"""Direct lookup and validation of tag-named document instructions."""

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

DEFAULT_DOC_SPECS_DIR = Path(__file__).resolve().parent.parent / "specs" / "doc"
DIMENSIONS = ("type", "audience", "tone", "review", "format", "theme")
TRIGGERS = ("create", "derive", "review", "revise", "render")
TRIGGER_ALIASES = {"draft": "create", "fold": "revise"}
TRIGGER_DIMENSIONS = {"create": ("type", "audience", "tone"), "derive": ("type", "audience", "tone"), "review": ("review",), "revise": (), "render": ("format", "theme")}
TRIGGER_SURFACES = {"create": ("doc_draft",), "derive": ("doc_derive", "doc_review"), "review": ("doc_review",), "revise": ("doc_fold",), "render": ()}
TRIGGER_FILES = {key: f"triggers/{key}.md" for key in TRIGGERS}
FACET_TAGS = {
    "type": ("ai-rule", "api", "architecture", "blog", "overview", "plan", "release-notes", "roadmap", "seed", "spec", "whitepaper"),
    "audience": ("ai", "developer", "non-technical", "student", "technical", "user"),
    "tone": ("default", "examples"),
    "review": ("automatable", "buildability", "compression", "rules", "scope", "viability", "web-page", "web-set"),
    "format": ("html", "markdown", "pdf"),
    "theme": ("dark", "light"),
}
FACET_ALIASES = {
    "review/cut": "review/scope",
    "review/kill": "review/viability",
    "review/build-it": "review/buildability",
    "review/ai-rules": "review/rules",
}
FACETS = {f"{dim}/{tag}": f"facets/{dim}/{tag}.md" for dim, tags in FACET_TAGS.items() for tag in tags}


class FacetError(ValueError):
    pass


@dataclass
class TriggerSpec:
    key: str
    version: str
    summary: str
    aliases: list[str]
    dimensions: list[str]
    applies_to: list[str]
    metadata: dict
    body: str


@dataclass
class FacetSpec:
    key: str
    dimension: str
    tag: str
    version: str
    summary: str
    aliases: list[str]
    applies_to: list[str]
    requires: list[dict]
    source: str | None
    params: dict[str, str]
    stages: list[dict]
    verdicts: list[str]
    metadata: dict
    body: str


def _trigger(key):
    key = TRIGGER_ALIASES.get(key, key)
    if key not in TRIGGERS:
        raise FacetError(f"Choose a trigger from {', '.join((*TRIGGERS, *TRIGGER_ALIASES))}")
    return key


def _read(specs_dir, path):
    root = DEFAULT_DOC_SPECS_DIR if specs_dir is None else specs_dir
    try:
        file = (root / path).resolve()
        if not file.is_relative_to(root.resolve()):
            raise FacetError(f"Keep {path} and its frontmatter under {root}")
        return file.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise FacetError(f"Check {path} frontmatter and file access") from exc


def _string(value):
    return isinstance(value, str) and bool(value.strip())


def _strings(value):
    return isinstance(value, list) and all(_string(item) for item in value)


def _header(text, path, field, key, fields):
    error = f"Check {path} frontmatter"
    match = re.fullmatch(r"---\r?\n(.*?)^---\r?\n(.*)", text, re.M | re.S)
    if not match or not match[2].strip():
        raise FacetError(f"{error} delimiters and supply a Markdown body")
    try:
        data = yaml.safe_load(match[1])
    except (yaml.YAMLError, ValueError) as exc:
        raise FacetError(f"{error} YAML") from exc
    allowed = {field, "version", "summary", "aliases", "applies_to"} | fields
    if not isinstance(data, dict) or data.keys() - allowed:
        raise FacetError(f"{error} keys: use {', '.join(sorted(allowed))}")
    if data.get(field) != key:
        raise FacetError(f"{error}: set {field} to {key}")
    for name in ("version", "summary"):
        if not _string(data.get(name)):
            raise FacetError(f"{error}: supply a non-empty string for {name}")
    for name in ("aliases", "applies_to"):
        if not _strings(data.get(name, [] if field == "facet" and name == "aliases" else None)):
            raise FacetError(f"{error}: supply a list of strings for {name}")
    return data, match[2].strip()


def parse_trigger(key, text):
    key = _trigger(key)
    path = TRIGGER_FILES[key]
    data, body = _header(text, path, "trigger", key, {"dimensions"})
    dims = data.get("dimensions", list(TRIGGER_DIMENSIONS[key]))
    if not _strings(dims) or set(dims) - set(DIMENSIONS):
        raise FacetError(f"Check {path} frontmatter: choose dimensions from {', '.join(DIMENSIONS)}")
    return TriggerSpec(key, data["version"], data["summary"], data["aliases"], dims, data["applies_to"], data, body)


def load_trigger(key, *, specs_dir=None):
    key = _trigger(key)
    return parse_trigger(key, _read(specs_dir, TRIGGER_FILES[key]))


def _stage(stage):
    return (
        isinstance(stage, dict)
        and stage.keys() - {"kind"} == {"role", "count", "isolated", "sees"}
        and stage.get("kind", "llm") in ("llm", "mechanical")
        and _string(stage["role"])
        and type(stage["count"]) is int
        and stage["count"] >= 1
        and isinstance(stage["isolated"], bool)
        and _strings(stage["sees"])
    )


def _lens(data, error):
    if "source" in data and not _string(data["source"]):
        raise FacetError(f"{error}: supply a non-empty source string")
    params = data.get("params", {})
    if not isinstance(params, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in params.items()):
        raise FacetError(f"{error}: map params from strings to strings")
    stages = data.get("stages")
    if not isinstance(stages, list) or not stages or not all(map(_stage, stages)):
        raise FacetError(f"{error}: supply stages with role, integer count >= 1, boolean isolated, sees list and optional kind llm or mechanical")
    if not data.get("verdicts") or not _strings(data["verdicts"]):
        raise FacetError(f"{error}: supply verdicts as a non-empty list of strings")


def parse_facet(key, text):
    return _parse_facet(key, text, f"facets/{key}.md")


def _parse_facet(key, text, path):
    dim, _, tag = key.partition("/")
    if dim not in DIMENSIONS or not tag or "/" in tag:
        raise FacetError(f"Use dimension/tag with dimension from {', '.join(DIMENSIONS)}")
    fields = {"requires"}
    if dim == "review":
        fields.update(("source", "params", "stages", "verdicts"))
    data, body = _header(text, path, "facet", key, fields)
    error = f"Check {path} frontmatter"
    applies = data["applies_to"]
    if not applies or set(applies) - set(TRIGGERS):
        raise FacetError(f"{error}: choose applies_to from {', '.join(TRIGGERS)}")
    requires = data.get("requires", [])
    if not isinstance(requires, list) or not all(isinstance(rule, dict) and rule and all(d in DIMENSIONS and values and _strings(values) for d, values in rule.items()) for rule in requires):
        raise FacetError(f"{error}: supply requires as a list of dimension mappings to non-empty tag lists from {', '.join(DIMENSIONS)}")
    if dim == "review":
        _lens(data, error)
    return FacetSpec(
        key,
        dim,
        tag,
        data["version"],
        data["summary"],
        data.get("aliases", []),
        applies,
        requires,
        data.get("source"),
        data.get("params", {}),
        data.get("stages", []),
        data.get("verdicts", []),
        data,
        body,
    )


def load_facet(key, *, specs_dir=None, extra_facets=None):
    registry = FACETS | FACET_ALIASES | (extra_facets or {})
    if key not in registry:
        raise FacetError(f"Choose a facet from {', '.join(registry)}")
    if registry[key] in registry:
        key = registry[key]
    path = registry[key]
    return _parse_facet(key, _read(specs_dir, path), path)


def resolve_selection(trigger_key, selections, *, specs_dir=None, extra_facets=None):
    trigger = load_trigger(trigger_key, specs_dir=specs_dir)
    loaded = []
    for dim, tag in selections.items():
        if dim not in trigger.dimensions:
            raise FacetError(f"{trigger.key} accepts dimensions: {', '.join(trigger.dimensions) or 'none'}")
        facet = load_facet(f"{dim}/{tag}", specs_dir=specs_dir, extra_facets=extra_facets)
        if facet.dimension != dim or trigger.key not in facet.applies_to:
            raise FacetError(f"Use {facet.key} under {facet.dimension} with {', '.join(facet.applies_to)}")
        loaded.append(facet)
    tags = {facet.dimension: facet.tag for facet in loaded}
    for facet in loaded:
        for rule in facet.requires:
            for dim, values in rule.items():
                if tags.get(dim) not in values:
                    raise FacetError(f"{facet.key} requires {dim} in {', '.join(values)}")
    return trigger, loaded


def list_facets(*, specs_dir=None, dimension=None, trigger=None):
    if dimension is not None and dimension not in DIMENSIONS:
        raise FacetError(f"Choose a dimension from {', '.join(DIMENSIONS)}")
    keys = TRIGGERS if trigger is None else (_trigger(trigger),)
    triggers = [load_trigger(key, specs_dir=specs_dir) for key in keys]
    groups = {}
    for dim, tags in FACET_TAGS.items():
        if dimension is not None and dimension != dim:
            continue
        if trigger is not None and dim not in triggers[0].dimensions:
            continue
        groups[dim] = {}
        for tag in tags:
            facet = load_facet(f"{dim}/{tag}", specs_dir=specs_dir)
            if trigger is None or triggers[0].key in facet.applies_to:
                groups[dim][tag] = facet.summary
    return {"triggers": {t.key: t.summary for t in triggers}, "facets": groups}
