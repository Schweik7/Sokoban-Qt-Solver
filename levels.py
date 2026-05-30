"""关卡库管理：以命名的 .sok 文本文件形式保存 / 读取关卡。"""

from __future__ import annotations

import re
from pathlib import Path

from board import Board

LEVELS_DIR = Path(__file__).resolve().parent / "levels"


def _safe_name(name: str) -> str:
    """把关卡名转换为安全的文件名。"""
    name = name.strip() or "未命名"
    name = re.sub(r'[\\/:*?"<>|]+', "_", name)
    return name


def ensure_dir() -> None:
    LEVELS_DIR.mkdir(parents=True, exist_ok=True)


def list_levels() -> list[str]:
    """返回关卡库中所有关卡名（按字母排序）。"""
    ensure_dir()
    return sorted(p.stem for p in LEVELS_DIR.glob("*.sok"))


def path_for(name: str) -> Path:
    return LEVELS_DIR / f"{_safe_name(name)}.sok"


def save_level(name: str, board: Board) -> Path:
    """保存关卡，首行写入 `; name: <关卡名>` 注释。"""
    ensure_dir()
    p = path_for(name)
    content = f"; name: {name}\n{board.to_text()}\n"
    p.write_text(content, encoding="utf-8")
    return p


def load_level(name: str) -> tuple[str, Board]:
    """读取关卡，返回 (关卡名, Board)。"""
    p = path_for(name)
    text = p.read_text(encoding="utf-8")
    display_name = name
    body_lines: list[str] = []
    for line in text.splitlines():
        m = re.match(r"\s*;\s*name:\s*(.+)", line)
        if m:
            display_name = m.group(1).strip()
            continue
        if line.lstrip().startswith(";"):
            continue
        body_lines.append(line)
    return display_name, Board.from_text("\n".join(body_lines))


def delete_level(name: str) -> None:
    p = path_for(name)
    if p.exists():
        p.unlink()


def exists(name: str) -> bool:
    return path_for(name).exists()
