"""滑冰解谜棋盘数据模型。

每个格子的「基底」是 墙 / 冰面 / 普通地面 三者之一；
另有「起点」与「终点」两个位置覆盖在某个非墙基底之上。
"""

from __future__ import annotations

from dataclasses import dataclass, field

Pos = tuple[int, int]


@dataclass
class IceBoard:
    rows: int = 10
    cols: int = 12
    walls: set[Pos] = field(default_factory=set)
    ice: set[Pos] = field(default_factory=set)   # 冰面；其余非墙格视为普通地面
    start: Pos | None = None
    goal: Pos | None = None

    # ------------------------------------------------------------- 基础

    def in_bounds(self, p: Pos) -> bool:
        return 0 <= p[0] < self.rows and 0 <= p[1] < self.cols

    def is_floor(self, p: Pos) -> bool:
        return self.in_bounds(p) and p not in self.walls and p not in self.ice

    # ------------------------------------------------------------- 编辑

    def clear_cell(self, p: Pos) -> None:
        self.walls.discard(p)
        self.ice.discard(p)
        if self.start == p:
            self.start = None
        if self.goal == p:
            self.goal = None

    def set_wall(self, p: Pos) -> None:
        self.ice.discard(p)
        if self.start == p:
            self.start = None
        if self.goal == p:
            self.goal = None
        self.walls.add(p)

    def set_ice(self, p: Pos) -> None:
        self.walls.discard(p)
        self.ice.add(p)

    def set_floor(self, p: Pos) -> None:
        """把该格设为普通地面（清除墙/冰，保留起点终点）。"""
        self.walls.discard(p)
        self.ice.discard(p)

    def set_start(self, p: Pos) -> None:
        if p in self.walls:
            return
        if self.goal == p:
            self.goal = None
        self.start = p

    def set_goal(self, p: Pos) -> None:
        if p in self.walls:
            return
        if self.start == p:
            self.start = None
        self.goal = p

    def resize(self, rows: int, cols: int) -> None:
        self.rows, self.cols = rows, cols
        self.walls = {p for p in self.walls if self.in_bounds(p)}
        self.ice = {p for p in self.ice if self.in_bounds(p)}
        if self.start is not None and not self.in_bounds(self.start):
            self.start = None
        if self.goal is not None and not self.in_bounds(self.goal):
            self.goal = None

    def clear_all(self) -> None:
        self.walls.clear()
        self.ice.clear()
        self.start = None
        self.goal = None

    # ------------------------------------------------------------- 序列化

    #  #=墙  :=冰面  (空格)=地面
    #  @=起点(地面) S=起点(冰面)  X=终点(地面) G=终点(冰面)
    def to_text(self) -> str:
        lines = []
        for r in range(self.rows):
            row = []
            for c in range(self.cols):
                p = (r, c)
                on_ice = p in self.ice
                if p in self.walls:
                    ch = "#"
                elif self.start == p:
                    ch = "S" if on_ice else "@"
                elif self.goal == p:
                    ch = "G" if on_ice else "X"
                elif on_ice:
                    ch = ":"
                else:
                    ch = " "
                row.append(ch)
            lines.append("".join(row).rstrip())
        return "\n".join(lines)

    @classmethod
    def from_text(cls, text: str) -> "IceBoard":
        lines = text.splitlines()
        while lines and lines[0].strip() == "":
            lines.pop(0)
        while lines and lines[-1].strip() == "":
            lines.pop()
        rows = max(len(lines), 1)
        cols = max((len(l) for l in lines), default=1)
        cols = max(cols, 1)
        b = cls(rows=rows, cols=cols)
        for r, line in enumerate(lines):
            for c, ch in enumerate(line):
                p = (r, c)
                if ch == "#":
                    b.walls.add(p)
                elif ch == ":":
                    b.ice.add(p)
                elif ch == "@":
                    b.start = p
                elif ch == "S":
                    b.start = p
                    b.ice.add(p)
                elif ch == "X":
                    b.goal = p
                elif ch == "G":
                    b.goal = p
                    b.ice.add(p)
        return b

    def copy(self) -> "IceBoard":
        return IceBoard(
            rows=self.rows,
            cols=self.cols,
            walls=set(self.walls),
            ice=set(self.ice),
            start=self.start,
            goal=self.goal,
        )
