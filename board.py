"""推箱子棋盘数据模型，供编辑器与播放器共享。"""

from __future__ import annotations

from dataclasses import dataclass, field

Pos = tuple[int, int]


@dataclass
class Board:
    rows: int = 10
    cols: int = 12
    walls: set[Pos] = field(default_factory=set)
    targets: set[Pos] = field(default_factory=set)
    boxes: set[Pos] = field(default_factory=set)
    player: Pos | None = None

    # ------------------------------------------------------------- 编辑操作

    def in_bounds(self, p: Pos) -> bool:
        return 0 <= p[0] < self.rows and 0 <= p[1] < self.cols

    def clear_cell(self, p: Pos) -> None:
        self.walls.discard(p)
        self.boxes.discard(p)
        self.targets.discard(p)
        if self.player == p:
            self.player = None

    def set_wall(self, p: Pos) -> None:
        self.clear_cell(p)
        self.walls.add(p)

    def set_box(self, p: Pos) -> None:
        if p in self.walls:
            return
        if self.player == p:
            self.player = None
        self.boxes.add(p)

    def set_target(self, p: Pos) -> None:
        if p in self.walls:
            return
        self.targets.add(p)

    def set_player(self, p: Pos) -> None:
        if p in self.walls or p in self.boxes:
            return
        self.player = p

    def resize(self, rows: int, cols: int) -> None:
        self.rows, self.cols = rows, cols
        self.walls = {p for p in self.walls if self.in_bounds(p)}
        self.targets = {p for p in self.targets if self.in_bounds(p)}
        self.boxes = {p for p in self.boxes if self.in_bounds(p)}
        if self.player is not None and not self.in_bounds(self.player):
            self.player = None

    def clear_all(self) -> None:
        self.walls.clear()
        self.targets.clear()
        self.boxes.clear()
        self.player = None

    # ------------------------------------------------------------- 序列化

    def to_text(self) -> str:
        """导出为标准 Sokoban 字符格式。

        # 墙  @ 玩家  + 玩家在目标上  $ 箱子  * 箱子在目标上  . 目标  (空格)地板
        """
        lines = []
        for r in range(self.rows):
            row = []
            for c in range(self.cols):
                p = (r, c)
                if p in self.walls:
                    ch = "#"
                elif self.player == p and p in self.targets:
                    ch = "+"
                elif self.player == p:
                    ch = "@"
                elif p in self.boxes and p in self.targets:
                    ch = "*"
                elif p in self.boxes:
                    ch = "$"
                elif p in self.targets:
                    ch = "."
                else:
                    ch = " "
                row.append(ch)
            lines.append("".join(row).rstrip())
        return "\n".join(lines)

    @classmethod
    def from_text(cls, text: str) -> "Board":
        lines = text.splitlines()
        # 去掉首尾空行
        while lines and lines[0].strip() == "":
            lines.pop(0)
        while lines and lines[-1].strip() == "":
            lines.pop()
        rows = len(lines)
        cols = max((len(l) for l in lines), default=0)
        rows = max(rows, 1)
        cols = max(cols, 1)
        b = cls(rows=rows, cols=cols)
        for r, line in enumerate(lines):
            for c, ch in enumerate(line):
                p = (r, c)
                if ch == "#":
                    b.walls.add(p)
                elif ch == "@":
                    b.player = p
                elif ch == "+":
                    b.player = p
                    b.targets.add(p)
                elif ch == "$":
                    b.boxes.add(p)
                elif ch == "*":
                    b.boxes.add(p)
                    b.targets.add(p)
                elif ch == ".":
                    b.targets.add(p)
        return b

    def copy(self) -> "Board":
        return Board(
            rows=self.rows,
            cols=self.cols,
            walls=set(self.walls),
            targets=set(self.targets),
            boxes=set(self.boxes),
            player=self.player,
        )
