"""Unit tests for LLMGateway (cache, cassette replay, chaos, circuit breaker) and security helpers."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import BaseModel

from app.core.security import create_magic_token, hmac_fingerprint, mask_identifier, verify_magic_token
from app.gateway.breaker import ProviderHealth
from app.gateway.cache import compute_cache_key
from app.gateway.cassette import CassetteStore
from app.gateway.chaos import ChaosState, set_chaos_state
from app.gateway.router import GatewayUnavailableError, LLMGateway
from app.gateway.slots import BreakerConfig, GatewayConfig, ProviderConfig, Slot, SlotConfig
from app.models.contracts import LLMInputs


class DummyJudgeOut(BaseModel):
    same_entity: bool
    confidence: float


def _test_gateway_config() -> GatewayConfig:
    return GatewayConfig(
        slots={
            "T1": SlotConfig(timeout_s=5.0, providers=["mock_t1"]),
        },
        providers={
            "mock_t1": ProviderConfig(
                name="mock_t1",
                adapter="openai_compat",
                family="test_family",
                base_url="https://example.invalid/v1",
                model="test-model",
                api_key_env="GROQ_API_KEY",
                vision=False,
                rpm=30,
            )
        },
        breaker=BreakerConfig(failures=2, window_s=60, cooldown_s=30),
    )


@pytest.mark.asyncio
async def test_gateway_cassette_replay_and_chaos(db_session, tmp_path: Path, monkeypatch) -> None:
    inputs = LLMInputs(
        prompt_version="v1",
        system_prompt="Judge match",
        user_prompt="A vs B",
    )
    key = compute_cache_key("T1", "DummyJudgeOut", inputs)
    cassettes = CassetteStore(tmp_path / "cassettes")
    cassettes.save(
        cache_key=key,
        slot="T1",
        provider="mock_t1",
        model="test-model",
        data={"same_entity": True, "confidence": 0.91},
        latency_ms=42,
    )

    gw = LLMGateway(config=_test_gateway_config(), session=db_session)
    gw.cassettes = cassettes

    res = await gw.call(Slot.T1, DummyJudgeOut, inputs, mode="REPLAY")
    assert res.mode == "REPLAY"
    assert res.data["same_entity"] is True
    assert res.latency_ms == 42

    # Chaos switch blocks CACHED/LIVE calls to T1
    set_chaos_state(db_session, ChaosState(judge_off=True))
    monkeypatch.setenv("GROQ_API_KEY", "dummy-key")
    with pytest.raises(GatewayUnavailableError, match="disabled by chaos"):
        await gw.call(Slot.T1, DummyJudgeOut, inputs, mode="CACHED")


def test_circuit_breaker_opens_and_half_opens() -> None:
    h = ProviderHealth(failure_threshold=2, window_s=60.0, cooldown_s=10.0, rpm_limit=30)
    assert h.state(now=100.0) == "CLOSED"
    h.record_failure(now=100.0)
    assert h.state(now=101.0) == "CLOSED"
    h.record_failure(now=102.0)
    assert h.state(now=103.0) == "OPEN"
    assert h.is_available(now=103.0) is False
    assert h.state(now=113.0) == "HALF_OPEN"
    assert h.is_available(now=113.0) is True
    h.record_success(250.0)
    assert h.state(now=114.0) == "CLOSED"


def test_security_hmac_masking_and_magic_tokens() -> None:
    fp1 = hmac_fingerprint("9182-7364 5501", "secret-key")
    fp2 = hmac_fingerprint("918273645501", "secret-key")
    assert fp1 == fp2
    assert mask_identifier("918273645501") == "••••••••5501"

    token = create_magic_token("VG-2026-0142", "sub_01", "token-secret")
    decoded = verify_magic_token(token, "token-secret")
    assert decoded == {"case_id": "VG-2026-0142", "submission_id": "sub_01"}
    assert verify_magic_token(token, "wrong-secret") is None
