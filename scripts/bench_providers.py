"""Day 1 Provider Qualification Benchmark (30 golden calls across 3 synthetic docs/prompts).

Usage:
  python scripts/bench_providers.py [--calls 30] [--dry-run]
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import io
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.settings import get_settings  # noqa: E402
from app.gateway.providers import call_gemini_native, call_openai_compat  # noqa: E402
from app.gateway.slots import ProviderConfig, load_gateway_config  # noqa: E402
from app.models.contracts import LLMInputs  # noqa: E402


class VisionBenchSchema(BaseModel):
    legal_name: str
    gstin: str
    pan: str
    ifsc: str


class TextBenchSchema(BaseModel):
    same_entity: bool
    relationship: str
    confidence: float


SYNTHETIC_DOCS = [
    {
        "legal_name": "Kaveri Precision Tooling Private Limited",
        "gstin": "27AABCK1234F1ZZ",
        "pan": "AABCK1234F",
        "ifsc": "HDFC0000123",
    },
    {
        "legal_name": "Sahyadri Bearings Private Limited",
        "gstin": "27AABCS1121D1Z5",
        "pan": "AABCS1121D",
        "ifsc": "HDFC0000240",
    },
    {
        "legal_name": "Cauvery Fasteners Private Limited",
        "gstin": "29AACCC2243F1Z1",
        "pan": "AACCC2243F",
        "ifsc": "ICIC0000047",
    },
]

TEXT_CASES = [
    ("Kaveri Precision Tooling Pvt. Ltd.", "Kaveri Precision Tooling Private Limited", True),
    ("Zenith Trading Co", "Zenith Traders LLP", False),
    ("Mueller Maschinenbau GmbH", "Müller Maschinenbau GmbH", True),
]


def _render_synthetic_doc_b64(doc: dict[str, str]) -> str:
    img = Image.new("RGB", (1000, 420), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=24)
    lines = [
        "SYNTHETIC TEST DATA - GST & BANK SUMMARY",
        f"Legal Name: {doc['legal_name']}",
        f"GSTIN: {doc['gstin']}",
        f"PAN: {doc['pan']}",
        f"IFSC: {doc['ifsc']}",
    ]
    y = 40
    for line in lines:
        draw.text((40, y), line, fill="black", font=font)
        y += 68
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


async def bench_provider(
    provider: ProviderConfig,
    api_key: str,
    calls: int,
    dry_run: bool,
) -> dict[str, Any]:
    latencies: list[int] = []
    valid_schema = 0
    accurate = 0
    rate_limited = 0
    errors = 0

    if dry_run:
        return {
            "provider": provider.name,
            "model": provider.model,
            "slot": "V1" if provider.vision else "T1",
            "calls": calls,
            "schema_valid_pct": "N/A (dry-run)",
            "accuracy_pct": "N/A (dry-run)",
            "p50_ms": "-",
            "p95_ms": "-",
            "err_429_503": 0,
            "status": "KEY_PRESENT" if api_key else "MISSING_KEY",
        }

    doc_images = [_render_synthetic_doc_b64(d) for d in SYNTHETIC_DOCS]

    for i in range(calls):
        t0 = time.perf_counter()
        try:
            if provider.vision:
                doc = SYNTHETIC_DOCS[i % len(SYNTHETIC_DOCS)]
                inputs = LLMInputs(
                    prompt_version="bench-v1",
                    system_prompt="Extract legal_name, gstin, pan, and ifsc accurately from the synthetic document.",
                    user_prompt="Extract the 4 fields as JSON.",
                    images_base64=[doc_images[i % len(doc_images)]],
                )
                schema: type[BaseModel] = VisionBenchSchema
            else:
                left, right, expected_same = TEXT_CASES[i % len(TEXT_CASES)]
                inputs = LLMInputs(
                    prompt_version="bench-t1",
                    system_prompt="Determine if two company names refer to the same legal entity.",
                    user_prompt=f"Name A: {left}\nName B: {right}\nReturn JSON with same_entity (bool), relationship (str), confidence (float).",
                )
                schema = TextBenchSchema

            if provider.adapter == "gemini_native":
                raw = await call_gemini_native(provider, api_key, schema, inputs, 15.0)
            else:
                raw = await call_openai_compat(provider, api_key, schema, inputs, 15.0)
            ms = int((time.perf_counter() - t0) * 1000)
            latencies.append(ms)
            parsed = schema.model_validate(raw)
            valid_schema += 1

            if provider.vision:
                doc = SYNTHETIC_DOCS[i % len(SYNTHETIC_DOCS)]
                v = parsed  # type: ignore[assignment]
                if (
                    getattr(v, "gstin", "").upper() == doc["gstin"]
                    and getattr(v, "pan", "").upper() == doc["pan"]
                    and getattr(v, "ifsc", "").upper() == doc["ifsc"]
                ):
                    accurate += 1
            else:
                _, _, expected_same = TEXT_CASES[i % len(TEXT_CASES)]
                if getattr(parsed, "same_entity", None) is expected_same:
                    accurate += 1

        except Exception as exc:
            errors += 1
            msg = str(exc)
            if "429" in msg or "503" in msg:
                rate_limited += 1
        # Gentle pacing to respect free-tier RPM limits
        await asyncio.sleep(max(0.2, 60.0 / max(1, provider.rpm) * 0.25))

    schema_pct = (valid_schema / calls) * 100.0
    acc_pct = (accurate / calls) * 100.0
    p50 = int(statistics.median(latencies)) if latencies else -1
    p95 = int(sorted(latencies)[max(0, int(len(latencies) * 0.95) - 1)]) if latencies else -1
    passed = schema_pct >= 95.0 and acc_pct >= 90.0

    return {
        "provider": provider.name,
        "model": provider.model,
        "slot": "V1" if provider.vision else "T1",
        "calls": calls,
        "schema_valid_pct": f"{schema_pct:.1f}%",
        "accuracy_pct": f"{acc_pct:.1f}%",
        "p50_ms": p50,
        "p95_ms": p95,
        "err_429_503": rate_limited,
        "status": "PASS" if passed else f"FAIL ({errors} err)",
    }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--calls", type=int, default=30, help="Calls per provider (design gate: 30)")
    parser.add_argument("--dry-run", action="store_true", help="Check configured keys without network calls")
    parser.add_argument(
        "--providers",
        nargs="*",
        default=None,
        help="Optional subset of provider names to benchmark",
    )
    args = parser.parse_args()

    settings = get_settings()
    cfg = load_gateway_config(settings.resolve_path(settings.providers_yaml))

    # Group by api_key_env so different API providers run in parallel while sharing per-key pacing
    by_env: dict[str, list[tuple[str, ProviderConfig, str]]] = {}
    skipped: list[dict[str, Any]] = []
    for name, prov in cfg.providers.items():
        if prov.dev_only:
            continue
        if args.providers and name not in args.providers:
            continue
        key = os.environ.get(prov.api_key_env, "") or getattr(settings, prov.api_key_env.lower(), "")
        if not key and not args.dry_run:
            skipped.append(
                {
                    "provider": name,
                    "model": prov.model,
                    "slot": "V1" if prov.vision else "T1",
                    "calls": 0,
                    "schema_valid_pct": "-",
                    "accuracy_pct": "-",
                    "p50_ms": "-",
                    "p95_ms": "-",
                    "err_429_503": 0,
                    "status": f"SKIPPED (missing {prov.api_key_env})",
                }
            )
            continue
        by_env.setdefault(prov.api_key_env, []).append((name, prov, key))

    async def run_group(items: list[tuple[str, ProviderConfig, str]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for _name, prov, key in items:
            out.append(await bench_provider(prov, key, args.calls, args.dry_run))
        return out

    group_results = await asyncio.gather(*(run_group(items) for items in by_env.values()))
    results: list[dict[str, Any]] = [r for grp in group_results for r in grp] + skipped

    lines = [
        "# Provider Qualification Benchmark",
        "",
        f"Calls per provider: `{args.calls}` | Mode: `{'dry-run' if args.dry_run else 'live'}`",
        "",
        "| Provider | Model | Role | Calls | Schema Valid | Field Acc | p50 (ms) | p95 (ms) | 429/503 | Gate |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in results:
        lines.append(
            f"| {r['provider']} | `{r['model']}` | {r['slot']} | {r['calls']} | "
            f"{r['schema_valid_pct']} | {r['accuracy_pct']} | {r['p50_ms']} | {r['p95_ms']} | "
            f"{r['err_429_503']} | {r['status']} |"
        )
    report = "\n".join(lines) + "\n"
    out_path = ROOT / "docs" / "notes" / "provider_benchmark.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report, encoding="utf-8")
    print(report)
    print(f"Saved benchmark table to {out_path}")


if __name__ == "__main__":
    asyncio.run(main())
