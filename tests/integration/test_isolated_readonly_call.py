"""Keyed isolated calls retain their declared inputs after scratch cleanup."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Integration test checking that a keyed isolated LLM call keeps its declared inputs, including render artifacts, as evidence blobs. It also checks that the call records no repo or conduct-file metadata and that the doc-scratch directory is fully removed afterward.
# relates: [clutch/effects.py, clutch/evidence/store.py, clutch/llm.py, clutch/llmeffect.py, clutch/providers.py, clutch/redact.py, clutch/timers.py]
# owner: engine
# verified: 14634c7e
# hash: 8d99ded48438e360074906054dab5aa8a39dae689cf8120ba89e10519cac38f9

import hashlib
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from clutch.effects import Effects
from clutch.evidence.store import EvidenceStore
from clutch.llm import IsolatedInput, LLMRequest
from clutch.llmeffect import llm_call
from clutch.providers import ProviderLLM, ProviderSession
from clutch.redact import Redactor
from clutch.timers import Timers
from tests.config_helpers import ENV, claude_ok
from tests.daemon_helpers import CoreRig
from tests.fakes import FakeFileSystem


@pytest.mark.asyncio
async def test_keyed_isolation():
    setup = FakeFileSystem()

    class MemoryPath(Path):
        """Keep CoreRig's checkout and config setup in memory too."""

        def mkdir(self, **kwargs):
            setup.mkdir(self)

        def write_text(self, text):
            setup.write(self, text.encode())

        def read_text(self):
            return setup.read_bytes(self).decode()

    root = MemoryPath("/checkout")
    rig = CoreRig(root, config_path=root / "config.yaml")
    cfg = rig.checkout.config
    rig.exec.run = AsyncMock(return_value=(0, claude_ok(), ""))
    seams = dict(journal=rig.journal, clock=rig.time, sleep=rig.checkout.sleep)
    session = ProviderSession(cfg, **seams, timers=Timers(**seams))
    client = ProviderLLM(cfg, exec_=rig.exec, fs=rig.fs, env=ENV, cwd=root, timeout=90, session=session)
    png = b"\x89PNG"
    inputs = (IsolatedInput("doc.md", b"draft"), IsolatedInput("render/a.png", png, "render_artifact", "sha256:" + hashlib.sha256(png).hexdigest()))
    req = LLMRequest("review", "inspect", "medium", "high", "memory", None, isolated=True, isolated_inputs=inputs)
    await llm_call(Effects(rig.journal), client, req, Redactor({}), ticket="memory", stem="memory", run_seq=0, attempt=0, call_seq=1)
    store = EvidenceStore(cfg.state_dir, rig.fs, rig.fs.read_bytes, rig.fs.size, lambda text: text)
    key = "llm/memory/0/review/0/1"
    start = store.read_record(key, "start")
    # Reading both records through the fake catches bypassed capture and checkout metadata.
    assert (start.process.isolated, start.process.conduct_file, start.repo, store.read_record(key, "end").repo) == (True, None, None, None)
    # Catch cleanup limited to direct files or deletion of retained evidence.
    scratch = cfg.state_dir / "doc-scratch"
    assert [p for p in rig.fs.files.keys() | rig.fs.directories if scratch in p.parents] == []
    assert [(item.path, store.get_blob(item.blob)) for item in start.isolated_inputs] == [(i.rel_path, i.content) for i in inputs]
