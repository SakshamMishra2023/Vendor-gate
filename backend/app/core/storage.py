"""Content-addressed object store for uploaded and fixture documents."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Protocol


class ObjectStore(Protocol):
    """Abstract storage interface so local filesystem and cloud bucket share one contract."""

    def put_bytes(self, data: bytes) -> str:
        """Store bytes and return their SHA-256 hex digest."""
        ...

    def get_bytes(self, sha256: str) -> bytes:
        """Retrieve bytes by SHA-256 hex digest."""
        ...

    def exists(self, sha256: str) -> bool:
        """Check whether an object with this SHA-256 exists."""
        ...


class FilesystemObjectStore:
    """Content-addressed local disk object store."""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = root_dir
        self.blobs_dir = root_dir / "blobs"
        self.blobs_dir.mkdir(parents=True, exist_ok=True)

    def _path_for(self, sha256: str) -> Path:
        if not sha256 or len(sha256) < 4:
            raise ValueError(f"Invalid sha256 key: {sha256!r}")
        return self.blobs_dir / sha256[:2] / sha256

    def put_bytes(self, data: bytes) -> str:
        digest = hashlib.sha256(data).hexdigest()
        target = self._path_for(digest)
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        return digest

    def get_bytes(self, sha256: str) -> bytes:
        target = self._path_for(sha256)
        if not target.exists():
            raise FileNotFoundError(f"Blob not found for sha256={sha256}")
        return target.read_bytes()

    def exists(self, sha256: str) -> bool:
        return self._path_for(sha256).exists()
