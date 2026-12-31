"""The LLM seam and its scripted fake."""

import asyncio
import hashlib
import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol, get_args

AgentTier = Literal["low", "medium", "high", "max"]
AgentEffort = Literal["low", "medium", "high", "max"]
TIERS = get_args(AgentTier)
CONDUCT_FILE_BASENAMES = frozenset({"claude.md", "agents.md"})


@dataclass(frozen=True)
class IsolatedInput:
    rel_path: str
    content: bytes
    kind: Literal["input", "render_artifact"] = "input"
    sha256: str | None = None

    @property
    def digest(self) -> str:
        return "sha256:" + hashlib.sha256(self.content).hexdigest()

    def __post_init__(self) -> None:
        path = self.rel_path
        if not isinstance(path, str) or "\\" in path or "\0" in path or any(part in ("", ".", "..") for part in path.split("/")):
            raise ValueError("use a relative POSIX file path without empty, . or .. segments")
        if path.split("/")[-1].lower() in CONDUCT_FILE_BASENAMES:
            raise ValueError("omit conduct files from isolated inputs")
        if not isinstance(self.content, bytes) or self.kind not in ("input", "render_artifact"):
            raise ValueError("provide bytes and an input or render_artifact kind")
        if self.sha256 is not None and (not isinstance(self.sha256, str) or self.sha256 != self.digest):
            raise ValueError("provide the matching sha256:<hex> digest")


@dataclass(frozen=True)
class LLMRequest:
    surface: str
    rendered: str
    tier: AgentTier
    effort: AgentEffort
    subject: str
    worktree: Path | None  # set for a cli Implement run only: the one surface granted write
    budget_usd: float | None = None
    kind: str | None = None
    isolated: bool = False
    isolated_inputs: tuple[IsolatedInput, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.isolated, bool) or (self.isolated and self.worktree is not None):
            raise ValueError("isolated must be a bool and requires worktree=None when true")
        if not isinstance(self.isolated_inputs, tuple) or not all(isinstance(item, IsolatedInput) for item in self.isolated_inputs):
            raise ValueError("provide a tuple of IsolatedInput entries")
        if self.isolated_inputs:
            if not self.isolated:
                raise ValueError("isolated_inputs requires isolated=True")
            paths = {Path(item.rel_path) for item in self.isolated_inputs}
            if len(paths) != len(self.isolated_inputs) or any(parent in paths for path in paths for parent in path.parents):
                raise ValueError("use unique isolated input paths without file/directory conflicts")
        if not isinstance(self.subject, str) or not self.subject:
            raise ValueError("subject must be a non-empty string")
        if self.budget_usd is not None and (type(self.budget_usd) not in (float, int) or not math.isfinite(self.budget_usd) or self.budget_usd < 0):
            raise ValueError("budget_usd must be finite and nonnegative, or null")


@dataclass(frozen=True)
class LLMResult:
    text: str
    input_tokens: int | None  # None when a cli stream reports no usage
    output_tokens: int | None
    provider: str
    model: str
    usd: float


class LLM(Protocol):
    kind: Literal["api", "cli"]

    async def call(self, req: LLMRequest) -> LLMResult: ...

    def abort_current(self) -> None:
        """Synchronous: returns only once the external writer can no longer mutate the worktree."""
        ...


class LLMAborted(Exception):
    pass


HANG = object()  # script item: block, ignoring cancellation, until abort_current -- a hung CLI's shape

ScriptItem = str | LLMResult | BaseException | Callable[[LLMRequest], "ScriptItem"] | object


class FakeLLM:
    """Scripted responses in order; records every request. Exhausting the script is a test defect."""

    kind: Literal["api", "cli"] = "cli"

    def __init__(self, script: Iterable[ScriptItem]) -> None:
        self.script = list(script)
        self.requests: list[LLMRequest] = []
        self.aborted = 0
        self._abort = asyncio.Event()

    async def call(self, req: LLMRequest) -> LLMResult:
        self.requests.append(req)
        if not self.script:
            raise AssertionError(f"FakeLLM script exhausted at call {len(self.requests)}; script one more response")
        item = self.script.pop(0)
        while callable(item) and not isinstance(item, type):
            item = item(req)
        if item is HANG:
            self._abort.clear()
            while not self._abort.is_set():
                try:
                    await self._abort.wait()
                except asyncio.CancelledError:
                    pass  # cancellation alone does not stop a hung writer; only abort_current does
            raise LLMAborted("aborted")
        if isinstance(item, BaseException):
            raise item
        if isinstance(item, LLMResult):
            return item
        if isinstance(item, str):
            return LLMResult(text=item, input_tokens=None, output_tokens=None, provider="fake", model="fake", usd=0.0)
        raise TypeError(f"unscriptable FakeLLM item {item!r}; use str, LLMResult, an exception, HANG, or a callable")

    def abort_current(self) -> None:
        self.aborted += 1
        self._abort.set()
