"""滑冰解谜求解器（逆向 BFS）。

规则：
  - 地图由 墙 / 冰面 / 普通地面 组成，含一个起点与一个终点。
  - 玩家选定一个方向后开始移动：
      * 每进入一格，若该格是「冰面」则继续朝同方向滑行；
      * 若进入「普通地面」（或终点所在的地面）则停下；
      * 若下一格是「墙」或越界则停在当前格。
  - 目标：让玩家「停」在终点格上（在冰面上滑过终点不算到达）。

求解采用「逆向思维」：从终点出发做反向 BFS。
  - 先对每个格子、每个方向预计算正向滑行的落点；
  - 反转得到「谁能一步滑到我」的前驱关系；
  - 从终点向外 BFS，沿途记录"朝终点更近一步"的方向；
  - 最后从起点顺着这些方向即可还原最短按键序列与逐格路径。
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

DIRECTIONS: dict[str, tuple[int, int]] = {
    "U": (-1, 0),
    "D": (1, 0),
    "L": (0, -1),
    "R": (0, 1),
}

Pos = tuple[int, int]


@dataclass
class IceSolveResult:
    directions: list[str] = field(default_factory=list)   # 逻辑按键序列，如 ['R','D',...]
    stops: list[Pos] = field(default_factory=list)         # 每次按键后的停留点（含起点）
    path: list[Pos] = field(default_factory=list)          # 逐格经过的所有坐标（含起点终点）
    explored: int = 0
    solved: bool = False
    message: str = ""


class IceSolver:
    def __init__(
        self,
        rows: int,
        cols: int,
        walls: set[Pos],
        ice: set[Pos],
        start: Pos,
        goal: Pos,
    ):
        self.rows = rows
        self.cols = cols
        self.walls = set(walls)
        self.ice = set(ice)
        self.start = start
        self.goal = goal

    # ----------------------------------------------------------------- 工具

    def _in_bounds(self, p: Pos) -> bool:
        return 0 <= p[0] < self.rows and 0 <= p[1] < self.cols

    def slide(self, pos: Pos, direction: str) -> Pos:
        """从 pos 朝 direction 滑行，返回停下的格子（被墙挡住则原地不动）。"""
        dr, dc = DIRECTIONS[direction]
        cur = pos
        while True:
            nxt = (cur[0] + dr, cur[1] + dc)
            if not self._in_bounds(nxt) or nxt in self.walls:
                break
            cur = nxt
            if cur not in self.ice:   # 落到非冰面（普通地面/终点地面）即停
                break
        return cur

    def _line_cells(self, a: Pos, b: Pos, direction: str) -> list[Pos]:
        """返回从 a（不含）滑到 b（含）沿途逐格坐标。"""
        dr, dc = DIRECTIONS[direction]
        cells: list[Pos] = []
        cur = a
        while cur != b:
            cur = (cur[0] + dr, cur[1] + dc)
            cells.append(cur)
        return cells

    # ----------------------------------------------------------------- 求解

    def solve(self) -> IceSolveResult:
        if self.start is None:
            return IceSolveResult(message="缺少起点。")
        if self.goal is None:
            return IceSolveResult(message="缺少终点。")
        if self.start in self.walls or self.goal in self.walls:
            return IceSolveResult(message="起点或终点位于墙内。")
        if self.start == self.goal:
            return IceSolveResult(
                directions=[], stops=[self.start], path=[self.start],
                solved=True, message="起点即终点。",
            )

        # 反向邻接表：rev[t] = 所有能一步滑到 t 的 (来源格, 方向)
        rev: dict[Pos, list[tuple[Pos, str]]] = {}
        for r in range(self.rows):
            for c in range(self.cols):
                p = (r, c)
                if p in self.walls:
                    continue
                for d in DIRECTIONS:
                    t = self.slide(p, d)
                    if t != p:
                        rev.setdefault(t, []).append((p, d))

        # 从终点反向 BFS
        dist: dict[Pos, int] = {self.goal: 0}
        nextmove: dict[Pos, tuple[str, Pos]] = {}   # nextmove[p] = (方向, 该方向滑到的更近格)
        q: deque[Pos] = deque([self.goal])
        explored = 0
        while q:
            node = q.popleft()
            explored += 1
            for prev, d in rev.get(node, ()):  # prev 朝 d 滑动可到 node
                if prev not in dist:
                    dist[prev] = dist[node] + 1
                    nextmove[prev] = (d, node)
                    q.append(prev)

        if self.start not in dist:
            return IceSolveResult(
                explored=explored,
                message="无解：起点无法停在终点上。",
            )

        # 顺着 nextmove 从起点还原路径
        directions: list[str] = []
        stops: list[Pos] = [self.start]
        path: list[Pos] = [self.start]
        cur = self.start
        while cur != self.goal:
            d, nxt = nextmove[cur]
            directions.append(d)
            path.extend(self._line_cells(cur, nxt, d))
            stops.append(nxt)
            cur = nxt

        return IceSolveResult(
            directions=directions,
            stops=stops,
            path=path,
            explored=explored,
            solved=True,
            message=f"找到解：{len(directions)} 次滑动，途经 {len(path) - 1} 格，扩展 {explored} 个状态。",
        )
