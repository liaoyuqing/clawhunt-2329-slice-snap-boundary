"""HTTP smoke tests for the clip validation endpoint (no database needed)."""
from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _payload() -> dict:
    return {
        "org_id": str(uuid.uuid4()),
        "site_id": str(uuid.uuid4()),
        "source_task_id": str(uuid.uuid4()),
        "subtitles": [
            {"index": i, "start_ms": i * 10_000, "end_ms": (i + 1) * 10_000, "text": f"第{i + 1}句。"}
            for i in range(4)
        ],
        "requested_clips": [{"clip_id": "P1", "start_ms": 10_000, "end_ms": 22_000, "rank": 1}],
        "sensitive_spans": [],
        "persist": False,
    }


def test_healthz() -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_validate_endpoint_returns_kept_clip() -> None:
    response = client.post("/api/v1/ip/clip-validations", json=_payload())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["persisted"] is False
    assert body["output_version_id"] is None
    report = body["report"]
    assert report["stats"] == {
        "requested": 1,
        "kept": 1,
        "discarded": 0,
        "discard_reasons": {"duration": 0, "sensitive": 0, "overlap": 0},
    }
    clip = report["clips"][0]
    assert (clip["status"], clip["start_ms"], clip["end_ms"], clip["duration_ms"]) == ("kept", 10_000, 40_000, 30_000)
    assert clip["lines"][0]["start_ms"] == 10_000
    assert clip["lines"][-1]["end_ms"] == 40_000


def test_validate_endpoint_rejects_inverted_interval() -> None:
    payload = _payload()
    payload["requested_clips"][0]["end_ms"] = 9_000
    response = client.post("/api/v1/ip/clip-validations", json=payload)
    assert response.status_code == 422
