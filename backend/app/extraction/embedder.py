"""CPU-only ONNX multilingual sentence embedder (intfloat/multilingual-e5-small)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from app.core.settings import get_settings


class LocalEmbedder:
    def __init__(self, model_dir: Path) -> None:
        self.model_dir = model_dir
        self._tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self._tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        self._tokenizer.enable_truncation(max_length=128)
        self._session = ort.InferenceSession(
            str(model_dir / "model.onnx"),
            providers=["CPUExecutionProvider"],
        )
        self._input_names = {i.name for i in self._session.get_inputs()}

    def embed(self, texts: list[str], *, prefix: str = "query: ") -> np.ndarray:
        if not texts:
            return np.zeros((0, 384), dtype=np.float32)
        prefixed = [f"{prefix}{t}" if prefix else t for t in texts]
        enc = self._tokenizer.encode_batch(prefixed)
        ids = np.array([e.ids for e in enc], dtype=np.int64)
        mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
        feeds: dict[str, np.ndarray] = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self._input_names:
            feeds["token_type_ids"] = np.zeros_like(ids)
        token_embeddings = self._session.run(None, feeds)[0]
        mask_f = mask[..., None].astype(np.float32)
        pooled = (token_embeddings * mask_f).sum(axis=1) / np.clip(mask_f.sum(axis=1), 1e-9, None)
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        return pooled / np.clip(norms, 1e-9, None)

    def similarity(self, a: str, b: str) -> float:
        vecs = self.embed([a, b])
        return float(np.clip(vecs[0] @ vecs[1], -1.0, 1.0))


@lru_cache(maxsize=1)
def get_local_embedder() -> LocalEmbedder | None:
    settings = get_settings()
    if settings.local_models == "off":
        return None
    models_dir = settings.resolve_path(settings.models_dir)
    candidates = [
        models_dir / "embedder" / "multilingual-e5-small",
        models_dir / "embedder",
    ]
    for cand in candidates:
        if (cand / "model.onnx").exists() and (cand / "tokenizer.json").exists():
            return LocalEmbedder(cand)
    return None
