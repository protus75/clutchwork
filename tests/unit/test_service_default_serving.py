"""Tests that StateService starts serving by default and reads CLUTCH_WORKSPACE on startup."""

import asyncio
from unittest.mock import AsyncMock, Mock

import duckdb
import pytest

from clutch import service


@pytest.mark.asyncio
async def test_state_service_defaults_to_serving_on_start(tmp_path):
    ran = asyncio.Event()

    async def fake_run(stop):
        ran.set()
        await stop.wait()

    factory = Mock(return_value=Mock(run=fake_run))
    state = service.StateService(
        tmp_path / "state.duckdb",
        tmp_path / "service.sock",
        workspace_dir=tmp_path / "ws",
        serve_factory=factory,
        server_factory=AsyncMock(return_value=Mock(wait_closed=AsyncMock())),
        chmod=Mock(),
    )
    state.db.connect = lambda _: duckdb.connect(":memory:")
    assert state.serve_active is True
    await state.start()
    try:
        await asyncio.wait_for(ran.wait(), timeout=2)
        status = state.serve_status()
        assert status["running"] is True
        assert status["workspace_dir"] == str((tmp_path / "ws").resolve())
        assert status["error"] is None
    finally:
        await state.stop()


def test_service_main_picks_up_clutch_workspace_and_serves_by_default(tmp_path, monkeypatch):
    ws = tmp_path / "workspace"
    monkeypatch.setenv("CLUTCH_WORKSPACE", str(ws))
    captured = []

    async def capture(state):
        captured.append((state.serve_active, state.workspace_dir))

    monkeypatch.setattr(service.StateService, "run", capture)
    service.main([])
    assert captured == [(True, ws)]
