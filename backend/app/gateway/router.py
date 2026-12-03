"""Health-weighted LLM Gateway with hedging, circuit breakers, two-layer validation, cache, and replay."""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.core.settings import Settings, get_settings
from app.gateway.breaker import ProviderHealth
from app.gateway.cache import compute_cache_key, get_cached_response, put_cached_response
from app.gateway.cassette import CassetteStore
from app.gateway.chaos import get_chaos_state, is_slot_blocked_by_chaos
from app.gateway.providers import ProviderCallError, call_gemini_native, call_openai_compat
from app.gateway.slots import GatewayConfig, ProviderConfig, Slot, load_gateway_config
from app.models.contracts import LLMInputs, LLMMode, LLMResult


class GatewayUnavailableError(Exception):
    """Raised when no provider can serve a slot (chaos disabled, open breakers, or REPLAY miss)."""


SemanticValidator = Callable[[BaseModel], bool]


class LLMGateway:
    def __init__(
        self,
        *,
        config: GatewayConfig | None = None,
        settings: Settings | None = None,
        session: Session | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        cfg_path = self.settings.resolve_path(self.settings.providers_yaml)
        self.config = config or load_gateway_config(cfg_path)
        self.session = session
        self.cassettes = CassetteStore(self.settings.resolve_path(self.settings.cassette_dir))
        self.health: dict[str, ProviderHealth] = {
            name: ProviderHealth(
                failure_threshold=self.config.breaker.failures,
                window_s=float(self.config.breaker.window_s),
                cooldown_s=float(self.config.breaker.cooldown_s),
                rpm_limit=p.rpm,
            )
            for name, p in self.config.providers.items()
        }

    def _get_api_key(self, provider: ProviderConfig) -> str:
        env_name = provider.api_key_env
        val = os.environ.get(env_name, "")
        if not val:
            val = getattr(self.settings, env_name.lower(), "")
        return val.strip()

    def _select_candidates(
        self,
        slot_name: str,
        *,
        needs_vision: bool,
        disabled_providers: set[str],
        allow_dev_only: bool = False,
    ) -> list[ProviderConfig]:
        slot_cfg = self.config.slots.get(slot_name)
        if slot_cfg is None:
            return []
        candidates: list[ProviderConfig] = []
        for pname in slot_cfg.providers:
            p = self.config.providers.get(pname)
            if p is None or pname in disabled_providers:
                continue
            if p.dev_only and not allow_dev_only:
                continue
            if needs_vision and not p.vision:
                continue
            if not self._get_api_key(p):
                continue
            h = self.health[pname]
            if h.is_available() and h.quota_headroom() > 0.0:
                candidates.append(p)
        candidates.sort(key=lambda p: self.health[p.name].score(), reverse=True)
        return candidates

    async def _invoke_provider(
        self,
        provider: ProviderConfig,
        schema: type[BaseModel],
        inputs: LLMInputs,
        timeout_s: float,
        semantic_validator: SemanticValidator | None = None,
    ) -> tuple[dict[str, Any], int]:
        api_key = self._get_api_key(provider)
        h = self.health[provider.name]
        h.record_request_start()
        t0 = time.perf_counter()
        try:
            if provider.adapter == "gemini_native":
                raw = await call_gemini_native(provider, api_key, schema, inputs, timeout_s)
            else:
                raw = await call_openai_compat(provider, api_key, schema, inputs, timeout_s)
            parsed = schema.model_validate(raw)
            if semantic_validator is not None and not semantic_validator(parsed):
                raise ProviderCallError(f"{provider.name} failed semantic validation")
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
            h.record_success(float(latency_ms))
            return parsed.model_dump(), latency_ms
        except ProviderCallError as exc:
            immediate = exc.status_code in {404, 429, 503}
            h.record_failure(immediate_open=immediate)
            raise ProviderCallError(str(exc), status_code=exc.status_code) from exc
        except (ValidationError, Exception) as exc:
            h.record_failure()
            raise ProviderCallError(str(exc)) from exc

    async def call(
        self,
        slot: Slot | str,
        schema: type[BaseModel],
        inputs: LLMInputs,
        *,
        critical: bool = False,
        mode: LLMMode | None = None,
        semantic_validator: SemanticValidator | None = None,
        allow_dev_only: bool = False,
    ) -> LLMResult:
        slot_name = slot.value if isinstance(slot, Slot) else str(slot)
        effective_mode: LLMMode = mode or self.settings.llm_mode
        cache_key = compute_cache_key(slot_name, schema.__name__, inputs)

        # 1. REPLAY mode: cassette or DB cache only
        if effective_mode == "REPLAY":
            cassette = self.cassettes.load(cache_key)
            if cassette is not None:
                parsed = schema.model_validate(cassette["data"])
                return LLMResult(
                    data=parsed.model_dump(),
                    provider=str(cassette.get("provider", "cassette")),
                    model=str(cassette.get("model", "cassette")),
                    mode="REPLAY",
                    latency_ms=int(cassette.get("latency_ms", 1)),
                    validated=True,
                    attempts=1,
                    cache_key=cache_key,
                )
            if self.session is not None:
                cached = get_cached_response(self.session, cache_key)
                if cached is not None:
                    parsed = schema.model_validate(cached["data"])
                    return LLMResult(
                        data=parsed.model_dump(),
                        provider=cached["provider"],
                        model=cached["model"],
                        mode="REPLAY",
                        latency_ms=cached["latency_ms"],
                        validated=True,
                        attempts=1,
                        cache_key=cache_key,
                    )
            raise GatewayUnavailableError(f"REPLAY miss for slot={slot_name} key={cache_key[:12]}")

        # 2. Check chaos toggles before live or cached execution
        disabled_providers: set[str] = set()
        if self.session is not None:
            chaos = get_chaos_state(self.session)
            if is_slot_blocked_by_chaos(chaos, slot_name):
                raise GatewayUnavailableError(f"Slot {slot_name} disabled by chaos switch")
            disabled_providers = set(chaos.disabled_providers)

        # 3. CACHED mode: check DB cache + cassette first
        if effective_mode == "CACHED":
            if self.session is not None:
                cached = get_cached_response(self.session, cache_key)
                if cached is not None:
                    parsed = schema.model_validate(cached["data"])
                    return LLMResult(
                        data=parsed.model_dump(),
                        provider=cached["provider"],
                        model=cached["model"],
                        mode="CACHED",
                        latency_ms=cached["latency_ms"],
                        validated=True,
                        attempts=1,
                        cache_key=cache_key,
                    )
            cassette = self.cassettes.load(cache_key)
            if cassette is not None:
                parsed = schema.model_validate(cassette["data"])
                return LLMResult(
                    data=parsed.model_dump(),
                    provider=str(cassette.get("provider", "cassette")),
                    model=str(cassette.get("model", "cassette")),
                    mode="CACHED",
                    latency_ms=int(cassette.get("latency_ms", 1)),
                    validated=True,
                    attempts=1,
                    cache_key=cache_key,
                )

        # 4. LIVE execution (with optional hedged request and failover)
        slot_cfg = self.config.slots.get(slot_name)
        if slot_cfg is None:
            raise GatewayUnavailableError(f"Unknown slot: {slot_name}")

        candidates = self._select_candidates(
            slot_name,
            needs_vision=bool(inputs.images_base64),
            disabled_providers=disabled_providers,
            allow_dev_only=allow_dev_only or (slot_name == "A1"),
        )
        if not candidates:
            raise GatewayUnavailableError(f"No healthy/configured providers available for slot {slot_name}")

        attempts = 0
        errors: list[str] = []

        # Hedged request when critical=True, >=2 candidates, and hedge_after_ms configured
        if critical and len(candidates) >= 2 and slot_cfg.hedge_after_ms:
            p1, p2 = candidates[0], candidates[1]
            attempts += 1
            t_primary = asyncio.create_task(
                self._invoke_provider(p1, schema, inputs, slot_cfg.timeout_s, semantic_validator)
            )
            done, _ = await asyncio.wait({t_primary}, timeout=slot_cfg.hedge_after_ms / 1000.0)
            if done and not t_primary.cancelled():
                try:
                    data, ms = t_primary.result()
                    return self._record_and_return(slot_name, inputs, cache_key, p1, data, ms, attempts)
                except Exception as exc:
                    errors.append(f"{p1.name}: {exc}")
            else:
                attempts += 1
                t_hedge = asyncio.create_task(
                    self._invoke_provider(p2, schema, inputs, slot_cfg.timeout_s, semantic_validator)
                )
                pending = {t_primary, t_hedge}
                while pending:
                    done_set, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                    for task in done_set:
                        prov = p1 if task is t_primary else p2
                        try:
                            data, ms = task.result()
                            for rem in pending:
                                rem.cancel()
                            return self._record_and_return(slot_name, inputs, cache_key, prov, data, ms, attempts)
                        except Exception as exc:
                            errors.append(f"{prov.name}: {exc}")
                candidates = candidates[2:]

        for prov in candidates:
            attempts += 1
            try:
                data, ms = await self._invoke_provider(
                    prov, schema, inputs, slot_cfg.timeout_s, semantic_validator
                )
                return self._record_and_return(slot_name, inputs, cache_key, prov, data, ms, attempts)
            except Exception as exc:
                errors.append(f"{prov.name}: {exc}")

        raise GatewayUnavailableError(f"All providers failed for slot {slot_name}: {'; '.join(errors)}")

    def _record_and_return(
        self,
        slot_name: str,
        inputs: LLMInputs,
        cache_key: str,
        provider: ProviderConfig,
        data: dict[str, Any],
        latency_ms: int,
        attempts: int,
    ) -> LLMResult:
        if self.session is not None:
            put_cached_response(
                self.session,
                cache_key=cache_key,
                slot=slot_name,
                prompt_version=inputs.prompt_version,
                provider=provider.name,
                model=provider.model,
                data=data,
                latency_ms=latency_ms,
            )
            self.session.commit()
        self.cassettes.save(
            cache_key=cache_key,
            slot=slot_name,
            provider=provider.name,
            model=provider.model,
            data=data,
            latency_ms=latency_ms,
        )
        return LLMResult(
            data=data,
            provider=provider.name,
            model=provider.model,
            mode="LIVE",
            latency_ms=latency_ms,
            validated=True,
            attempts=attempts,
            cache_key=cache_key,
        )
