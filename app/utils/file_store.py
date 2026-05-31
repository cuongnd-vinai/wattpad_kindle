from __future__ import annotations

from pathlib import Path
from uuid import uuid4


def create_work_dir(base_dir: Path, prefix: str = "job") -> Path:
    work_dir = base_dir / f"{prefix}-{uuid4().hex}"
    work_dir.mkdir(parents=True, exist_ok=True)
    return work_dir


def remove_path(path: Path) -> None:
    if path.exists():
        if path.is_dir():
            for child in sorted(path.rglob("*"), reverse=True):
                if child.is_file() or child.is_symlink():
                    child.unlink(missing_ok=True)
                elif child.is_dir():
                    child.rmdir()
            path.rmdir()
        else:
            path.unlink()

