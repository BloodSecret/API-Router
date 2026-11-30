import json
from pathlib import Path
import time

import pytest

from app.core.proxy_events import ProxyEventMonitor
from app.core.registry import ModelRegistry
from app.core.routing import SourceStage


def test_proxy_events_persist_independent_cooldowns(tmp_path: Path):
    registry = ModelRegistry(tmp_path / "router.db")
    registry.upsert_provider("p", "Provider")
    registry.upsert_credential("c1", provider_id="p", name="One", keyring_ref="REF1")
    registry.upsert_credential("c2", provider_id="p", name="Two", keyring_ref="REF2")
    registry.discover_models("c1", ["m1", "m2"])
    registry.discover_models("c2", ["m1"])
    sources = [s for m in registry.list_models() for s in m["sources"]]
    first = next(s for s in sources if s["credential_id"] == "c1" and s["model_id"] == "m1")
    other = next(s for s in sources if s["credential_id"] == "c2")
    events = tmp_path / "events.jsonl"
    clock = [time.time()]
    monitor = ProxyEventMonitor(registry, events, clock=lambda: clock[0])
    for _ in range(5):
        with events.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"event": "failure", "source_id": first["id"], "status": 429}) + "\n")
        monitor.process()
    assert registry.get_source(first["id"])["status"] == "cooldown"
    assert registry.get_source(first["id"])["consecutive_errors"] == 5
    assert registry.get_source(other["id"])["consecutive_errors"] == 0
    clock[0] += 86400
    monitor.restore()
    assert registry.get_source(first["id"])["status"] == "active"
    state = monitor.tracker.get(monitor._source(registry.get_source(first["id"])))
    assert state.stage == SourceStage.COOLDOWN_24H
    assert state.consecutive_errors == 5
    with events.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"event": "success", "source_id": first["id"]}) + "\n")
    monitor.process()
    assert registry.get_source(first["id"])["consecutive_errors"] == 0
    assert registry.get_source(first["id"])["cooldown_until"] is None
    registry.close()
