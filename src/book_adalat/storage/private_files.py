from __future__ import annotations

import contextlib
import uuid
from pathlib import Path


class PrivateFileStore:
    """Stores private uploads and synthesized audio strictly under generated UUID filenames."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, relative_name: str) -> Path:
        if "/" in relative_name or "\\" in relative_name or ".." in relative_name:
            raise ValueError("Invalid private storage path.")
        candidate = (self.root / relative_name).resolve()
        if candidate.parent != self.root:
            raise ValueError("Private storage path escaped root directory.")
        return candidate

    def save_bytes(self, data: bytes, *, extension: str) -> str:
        clean_ext = extension.lstrip(".").lower()
        if clean_ext not in {"jpg", "png", "wav", "bin"}:
            raise ValueError(f"Unsupported private file extension: {clean_ext}")
        name = f"{uuid.uuid4().hex}.{clean_ext}"
        target = self._safe_path(name)
        tmp = self.root / f".{name}.tmp"
        tmp.write_bytes(data)
        tmp.replace(target)
        return name

    def read_bytes(self, relative_name: str) -> bytes:
        target = self._safe_path(relative_name)
        return target.read_bytes()

    def exists(self, relative_name: str) -> bool:
        try:
            target = self._safe_path(relative_name)
        except ValueError:
            return False
        return target.is_file()

    def delete(self, relative_name: str) -> None:
        try:
            target = self._safe_path(relative_name)
        except ValueError:
            return
        if target.exists():
            with contextlib.suppress(OSError):
                target.unlink()

    def list_filenames(self) -> set[str]:
        if not self.root.exists():
            return set()
        return {p.name for p in self.root.iterdir() if p.is_file() and not p.name.startswith(".")}
