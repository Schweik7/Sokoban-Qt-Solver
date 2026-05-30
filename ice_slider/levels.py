"""滑冰关卡库管理：命名的 .ice 文本文件。"""

from __future__ import annotations

import re
from pathlib import Path

from board import IceBoard

LEVELS_DIR = Path(__file__).resolve().parent / "levels"


def _safe_name(name: str) -> str:
    name = name.strip() or "未命名"
    return re.sub(r'[\\/:*?"<>|]+', "_", name)


def ensure_dir() -> None:
    LEVELS_DIR.mkdir(parents=True, exist_ok=True)


def list_levels() -> list[str]:
    ensure_dir()
    return sorted(p.stem for p in LEVELS_DIR.glob("*.ice"))


def path_for(name: str) -> Path:
    return LEVELS_DIR / f"{_safe_name(name)}.ice"


def save_level(name: str, board: IceBoard) -> Path:
    ensure_dir()
    p = path_for(name)
    p.write_text(f"; name: {name}\n{board.to_text()}\n", encoding="utf-8")
    return p


def load_level(name: str) -> tuple[str, IceBoard]:
    text = path_for(name).read_text(encoding="utf-8")
    display = name
    body: list[str] = []
    for line in text.splitlines():
        m = re.match(r"\s*;\s*name:\s*(.+)", line)
        if m:
            display = m.group(1).strip()
            continue
        if line.lstrip().startswith(";"):
            continue
        body.append(line)
    return display, IceBoard.from_text("\n".join(body))


def delete_level(name: str) -> None:
    p = path_for(name)
    if p.exists():
        p.unlink()


def exists(name: str) -> bool:
    return path_for(name).exists()
