"""Unit tests for StageRunner, incremental skipping, and FastAPI Step 1 endpoints."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core import db as db_mod
from app.core.events import verify_chain
from app.engine.runner import StageRunner
from app.main import app
from app.models.orm import CaseORM, RunORM
from app.stages.dummy import build_dummy_stages


@pytest.mark.asyncio
async def test_dummy_stage_runner_and_incremental_skip(db_session) -> None:
    db_session.add(CaseORM(case_id="VG-RUN-1", vendor_name="Kaveri Test", country="IN", current_status="PROCESSING"))
    db_session.add(RunORM(run_id="run_1", case_id="VG-RUN-1", submission_id="sub_1", status="QUEUED", mode="REPLAY"))
    db_session.commit()

    runner = StageRunner(build_dummy_stages())
    results = await runner.run_pipeline(
        db_session,
        run_id="run_1",
        case_id="VG-RUN-1",
        submission_id="sub_1",
        mode="REPLAY",
        initial_state={"vendor_name": "Kaveri Test"},
    )
    assert [r.stage for r in results] == ["S0", "S1", "S2"]
    assert all(r.status == "passed" for r in results)

    v = verify_chain(db_session, "VG-RUN-1")
    assert v.verified is True
    assert v.event_count >= 12

    # Incremental run where only "documents" changed -> S0 (reads {"submission"}) is skipped
    db_session.add(RunORM(run_id="run_2", case_id="VG-RUN-1", submission_id="sub_2", status="QUEUED", mode="REPLAY"))
    db_session.commit()
    results_inc = await runner.run_pipeline(
        db_session,
        run_id="run_2",
        case_id="VG-RUN-1",
        submission_id="sub_2",
        mode="REPLAY",
        affected_inputs={"documents"},
    )
    assert results_inc[0].status == "skipped"
    assert results_inc[1].status == "passed"
    assert results_inc[2].status == "passed"
    assert verify_chain(db_session, "VG-RUN-1").verified is True


def test_step1_api_endpoints_and_sse_resume(tmp_path: Path, monkeypatch) -> None:
    test_db = tmp_path / "api_test.db"
    engine = db_mod.build_engine(f"sqlite:///{test_db.as_posix()}")
    db_mod.init_db(engine)
    factory = db_mod.sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    monkeypatch.setattr(db_mod, "_engine", engine)
    monkeypatch.setattr(db_mod, "_SessionLocal", factory)
    # Also patch imported references in routers
    from app.api import runs as runs_api

    monkeypatch.setattr(runs_api, "get_session_factory", lambda: factory)

    with TestClient(app) as client:
        h = client.get("/api/health")
        assert h.status_code == 200
        assert h.json()["db_ok"] is True

        # Trigger dummy 3-stage run
        resp = client.post(
            "/api/dev/dummy-run",
            json={"vendor_name": "Kaveri Precision Tooling Private Limited", "mode": "REPLAY"},
        )
        assert resp.status_code == 200
        created = resp.json()
        run_id = created["run_id"]
        case_id = created["case_id"]

        # Wait briefly for background asyncio task to finish
        detail = None
        for _ in range(30):
            r = client.get(f"/api/runs/{run_id}")
            assert r.status_code == 200
            detail = r.json()
            if detail["status"] == "COMPLETED":
                break
            time.sleep(0.05)

        assert detail is not None
        assert detail["status"] == "COMPLETED"
        assert detail["case_status"] == "APPROVED"
        assert len(detail["events"]) >= 10

        # Verify hash chain via API
        ver = client.get(f"/api/ledger/verify/{case_id}")
        assert ver.status_code == 200
        assert ver.json()["verified"] is True

        # Resumable poll from seq=5
        poll = client.get(f"/api/runs/{run_id}/events/poll?after=5")
        assert poll.status_code == 200
        polled_seqs = [e["seq"] for e in poll.json()["events"]]
        assert all(s > 5 for s in polled_seqs)

        # SSE stream with Last-Event-ID / ?after=5 resumes cleanly and ends on run.eof
        with client.stream("GET", f"/api/runs/{run_id}/events?after=5") as sse:
            body = "".join(sse.iter_text())
        assert "run.eof" in body
        assert f"id: {detail['events'][-1]['seq']}" in body
        # Ensure chaos toggle persists in DB
        c_res = client.post("/api/chaos", json={"preset": "judge_off"})
        assert c_res.status_code == 200
        assert c_res.json()["chaos"]["judge_off"] is True
        h2 = client.get("/api/health").json()
        assert h2["chaos"]["judge_off"] is True
        client.post("/api/chaos", json={"preset": "none"})
    engine.dispose()
