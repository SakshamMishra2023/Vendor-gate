"""Monotonicity Property Test (Section 6.1 & 7.8).

Proves that for every scenario s and every chaos toggle c in:
{all_ai_off, vision_off, judge_off, writer_off, registries_off}:
    friction(s, c) >= friction(s, normal)
where friction ordering is: APPROVED (0) < PENDING (1) < UNDER_REVIEW (2) < REJECTED (3).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from fixtures.scenarios.generator import build_all_scenarios  # noqa: E402

from app.core.db import build_engine, init_db  # noqa: E402
from app.engine.pipeline import execute_new_submission  # noqa: E402
from app.gateway.chaos import ChaosState, set_chaos_state  # noqa: E402
from app.models.orm import DecisionORM  # noqa: E402

FRICTION_RANK = {
    "APPROVED": 0,
    "PENDING": 1,
    "UNDER_REVIEW": 2,
    "REJECTED": 3,
}

CHAOS_PRESETS = [
    "all_ai_off",
    "vision_off",
    "judge_off",
    "writer_off",
    "registries_off",
]


@pytest.fixture
def clean_session(tmp_path):
    eng = build_engine(f"sqlite:///{(tmp_path / 'monotonicity.db').as_posix()}")
    init_db(eng)
    session = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)()
    yield session
    session.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("preset", CHAOS_PRESETS)
async def test_monotonicity_happy_in(clean_session, preset):
    """Happy path should remain APPROVED or become PENDING under chaos, never relaxing."""
    scenarios = build_all_scenarios()
    scen = scenarios["happy_in"]

    # 1. Normal run
    set_chaos_state(clean_session, ChaosState())
    clean_session.commit()
    _, _, rid_norm = await execute_new_submission(
        clean_session,
        submission_payload=scen["submission"],
        uploaded_files=scen["files"],
        mode="REPLAY",
    )
    dec_norm = clean_session.get(DecisionORM, rid_norm)
    assert dec_norm is not None
    norm_status = dec_norm.internal_status
    norm_rank = FRICTION_RANK[norm_status]

    # 2. Chaos run
    set_chaos_state(clean_session, ChaosState.from_preset(preset))
    clean_session.commit()
    _, _, rid_chaos = await execute_new_submission(
        clean_session,
        submission_payload=scen["submission"],
        uploaded_files=scen["files"],
        mode="REPLAY",
    )
    dec_chaos = clean_session.get(DecisionORM, rid_chaos)
    assert dec_chaos is not None
    chaos_status = dec_chaos.internal_status
    chaos_rank = FRICTION_RANK[chaos_status]

    # Monotonicity check
    assert chaos_rank >= norm_rank, (
        f"Monotonicity violation on {preset}: "
        f"friction decreased from {norm_status} ({norm_rank}) to {chaos_status} ({chaos_rank})"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("preset", CHAOS_PRESETS)
async def test_monotonicity_adversarial_ec1(clean_session, preset):
    """Adversarial scenario (EC1) must never become easier to approve under any chaos toggle."""
    scenarios = build_all_scenarios()
    scen = scenarios["ec1_beneficiary_mismatch"]

    # 1. Normal run
    set_chaos_state(clean_session, ChaosState())
    clean_session.commit()
    _, _, rid_norm = await execute_new_submission(
        clean_session,
        submission_payload=scen["submission"],
        uploaded_files=scen["files"],
        mode="REPLAY",
    )
    dec_norm = clean_session.get(DecisionORM, rid_norm)
    assert dec_norm is not None
    norm_status = dec_norm.internal_status
    norm_rank = FRICTION_RANK[norm_status]

    # 2. Chaos run
    set_chaos_state(clean_session, ChaosState.from_preset(preset))
    clean_session.commit()
    _, _, rid_chaos = await execute_new_submission(
        clean_session,
        submission_payload=scen["submission"],
        uploaded_files=scen["files"],
        mode="REPLAY",
    )
    dec_chaos = clean_session.get(DecisionORM, rid_chaos)
    assert dec_chaos is not None
    chaos_status = dec_chaos.internal_status
    chaos_rank = FRICTION_RANK[chaos_status]

    assert chaos_rank >= norm_rank, (
        f"Monotonicity violation on EC1 with {preset}: "
        f"friction decreased from {norm_status} ({norm_rank}) to {chaos_status} ({chaos_rank})"
    )


@pytest.mark.asyncio
async def test_monotonicity_matrix_comprehensive(clean_session):
    """Verifies the complete 3-scenario x 5-toggle monotonicity grid in batch."""
    scenarios = build_all_scenarios()
    test_cases = ["happy_in", "ec1_beneficiary_mismatch", "ec4_rejection_evasion"]

    for sid in test_cases:
        scen = scenarios[sid]
        set_chaos_state(clean_session, ChaosState())
        clean_session.commit()
        _, _, rid_norm = await execute_new_submission(
            clean_session,
            submission_payload=scen["submission"],
            uploaded_files=scen["files"],
            mode="REPLAY",
        )
        dec_norm = clean_session.get(DecisionORM, rid_norm)
        assert dec_norm is not None
        base_status = dec_norm.internal_status
        base_rank = FRICTION_RANK[base_status]

        for preset in CHAOS_PRESETS:
            set_chaos_state(clean_session, ChaosState.from_preset(preset))
            clean_session.commit()
            _, _, rid_c = await execute_new_submission(
                clean_session,
                submission_payload=scen["submission"],
                uploaded_files=scen["files"],
                mode="REPLAY",
            )
            dec_c = clean_session.get(DecisionORM, rid_c)
            assert dec_c is not None
            c_status = dec_c.internal_status
            c_rank = FRICTION_RANK[c_status]
            assert c_rank >= base_rank, (
                f"Monotonicity failure on scenario '{sid}' with preset '{preset}': "
                f"base {base_status} ({base_rank}) -> chaos {c_status} ({c_rank})"
            )
