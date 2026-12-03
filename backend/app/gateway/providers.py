"""Provider adapters (OpenAI-compatible & Gemini native) using httpx with zero SDK lock-in."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx
from pydantic import BaseModel

from app.gateway.slots import ProviderConfig
from app.models.contracts import LLMInputs


class ProviderCallError(Exception):
    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def extract_json_object(text: str) -> dict[str, Any]:
    """Parse JSON from raw text, stripping markdown code fences if present."""
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped, flags=re.IGNORECASE)
        stripped = re.sub(r"\s*```$", "", stripped)
    try:
        parsed = json.loads(stripped)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", stripped, flags=re.DOTALL)
    if match:
        parsed = json.loads(match.group(0))
        if isinstance(parsed, dict):
            return parsed
    raise ProviderCallError("Model output did not contain a valid JSON object")


async def call_openai_compat(
    provider: ProviderConfig,
    api_key: str,
    schema: type[BaseModel],
    inputs: LLMInputs,
    timeout_s: float,
) -> dict[str, Any]:
    url = f"{provider.base_url.rstrip('/')}/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

    schema_json = json.dumps(schema.model_json_schema(), ensure_ascii=False)
    sys_msg = (
        f"{inputs.system_prompt}\n\n"
        f"Return ONLY a valid JSON object conforming strictly to this JSON Schema:\n{schema_json}"
    )

    if inputs.images_base64 and provider.vision:
        user_content: Any = [{"type": "text", "text": inputs.user_prompt}]
        for b64 in inputs.images_base64:
            user_content.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}})
    else:
        user_content = inputs.user_prompt

    payload: dict[str, Any] = {
        "model": provider.model,
        "messages": [
            {"role": "system", "content": sys_msg},
            {"role": "user", "content": user_content},
        ],
        "temperature": inputs.temperature,
        "max_tokens": inputs.max_tokens,
        "response_format": {"type": "json_object"},
    }

    async with httpx.AsyncClient(timeout=timeout_s) as client:
        resp = await client.post(url, headers=headers, json=payload)

    if resp.status_code >= 400:
        raise ProviderCallError(
            f"{provider.name} HTTP {resp.status_code}: {resp.text[:300]}",
            status_code=resp.status_code,
        )

    body = resp.json()
    choices = body.get("choices") or []
    if not choices:
        raise ProviderCallError(f"{provider.name} returned empty choices")
    content = choices[0].get("message", {}).get("content", "")
    if isinstance(content, list):
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return extract_json_object(str(content))


async def call_gemini_native(
    provider: ProviderConfig,
    api_key: str,
    schema: type[BaseModel],
    inputs: LLMInputs,
    timeout_s: float,
) -> dict[str, Any]:
    url = f"{provider.base_url.rstrip('/')}/models/{provider.model}:generateContent"
    params = {"key": api_key}

    parts: list[dict[str, Any]] = [{"text": inputs.user_prompt}]
    if inputs.images_base64 and provider.vision:
        for b64 in inputs.images_base64:
            parts.append({"inline_data": {"mime_type": "image/png", "data": b64}})

    schema_json = json.dumps(schema.model_json_schema(), ensure_ascii=False)
    payload: dict[str, Any] = {
        "system_instruction": {
            "parts": [
                {
                    "text": (
                        f"{inputs.system_prompt}\n\n"
                        f"Respond with a single valid JSON object matching:\n{schema_json}"
                    )
                }
            ]
        },
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "temperature": inputs.temperature,
            "maxOutputTokens": inputs.max_tokens,
            "responseMimeType": "application/json",
        },
    }

    async with httpx.AsyncClient(timeout=timeout_s) as client:
        resp = await client.post(url, params=params, json=payload)

    if resp.status_code >= 400:
        raise ProviderCallError(
            f"{provider.name} HTTP {resp.status_code}: {resp.text[:300]}",
            status_code=resp.status_code,
        )

    body = resp.json()
    candidates = body.get("candidates") or []
    if not candidates:
        raise ProviderCallError(f"{provider.name} returned no candidates")
    cand_parts = candidates[0].get("content", {}).get("parts") or []
    text = "".join(p.get("text", "") for p in cand_parts if isinstance(p, dict))
    return extract_json_object(text)
