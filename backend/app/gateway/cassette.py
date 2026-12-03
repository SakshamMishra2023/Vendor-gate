"""File-backed cassette store in fixtures/cassettes/ for deterministic REPLAY mode."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class CassetteStore:
    def __init__(self, cassette_dir: Path) -> None:
        self.cassette_dir = cassette_dir
        self.cassette_dir.mkdir(parents=True, exist_ok=True)

    def _path_for(self, cache_key: str) -> Path:
        return self.cassette_dir / f"{cache_key}.json"

    def load(self, cache_key: str) -> dict[str, Any] | None:
        path = self._path_for(cache_key)
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def save(
        self,
        *,
        cache_key: str,
        slot: str,
        provider: str,
        model: str,
        data: dict[str, Any],
        latency_ms: int,
    ) -> Path:
        path = self._path_for(cache_key)
        record = {
            "cache_key": cache_key,
            "slot": slot,
            "provider": provider,
            "model": model,
            "latency_ms": latency_ms,
            "data": data,
        }
        path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
        return path

    def count(self) -> int:
        return len(list(self.cassette_dir.glob("*.json")))
