"""Sokoban 求解器。

使用基于"推动 (push)"的 A* 搜索：
- 状态 = (箱子位置集合, 玩家可达区域的规范化坐标)
- 通过对每个箱子尝试 4 个方向的推动来扩展后继状态
- 启发函数 = 每个箱子到最近目标的曼哈顿距离之和（可采纳）
- 预先计算"死格 (dead square)"用于剪枝：箱子一旦进入死格便永远无法到达任何目标

最终把"推动序列"还原为玩家逐步移动序列 (U/D/L/R)，便于 GUI 逐步播放。
"""

from __future__ import annotations

import heapq
from collections import deque
from dataclasses import dataclass, field
from typing import Iterable

# 方向：上 下 左 右，使用 (行增量, 列增量)
DIRECTIONS: dict[str, tuple[int, int]] = {
    "U": (-1, 0),
    "D": (1, 0),
    "L": (0, -1),
    "R": (0, 1),
}

Pos = tuple[int, int]


@dataclass
class SolveResult:
    """求解结果。"""

    moves: list[str] = field(default_factory=list)        # 玩家逐步移动序列，如 ['U','L','L',...]
    pushes: int = 0                                        # 推动次数
    explored: int = 0                                      # 搜索扩展的状态数
    solved: bool = False
    message: str = ""


class SokobanSolver:
    def __init__(
        self,
        rows: int,
        cols: int,
        walls: set[Pos],
        targets: set[Pos],
        boxes: set[Pos],
        player: Pos,
    ):
        self.rows = rows
        self.cols = cols
        self.walls = set(walls)
        self.targets = frozenset(targets)
        self.start_boxes = frozenset(boxes)
        self.start_player = player
        self.dead_squares = self._compute_dead_squares()

    # ----------------------------------------------------------------- 基础工具

    def _in_bounds(self, p: Pos) -> bool:
        return 0 <= p[0] < self.rows and 0 <= p[1] < self.cols

    def _is_wall(self, p: Pos) -> bool:
        # 越界一律视为墙
        return (not self._in_bounds(p)) or (p in self.walls)

    def _free(self, p: Pos, boxes: frozenset[Pos]) -> bool:
        """该格是否可供玩家站立 / 箱子停放（非墙且无箱子）。"""
        return (not self._is_wall(p)) and (p not in boxes)

    # --------------------------------------------------------------- 死格计算

    def _compute_dead_squares(self) -> set[Pos]:
        """从所有目标出发做反向 BFS（拉箱子），标记所有"活格"。

        非墙且未被标记为活格的格子即为死格。
        从活格 `to` 反推：推动 from->to (方向 d) 需要 from 与 from-d 均非墙。
        """
        alive: set[Pos] = set()
        queue: deque[Pos] = deque()
        for t in self.targets:
            if not self._is_wall(t):
                alive.add(t)
                queue.append(t)

        while queue:
            to = queue.popleft()
            for dr, dc in DIRECTIONS.values():
                frm = (to[0] - dr, to[1] - dc)            # from = to - d
                behind = (frm[0] - dr, frm[1] - dc)       # 玩家站位 = from - d
                if frm in alive:
                    continue
                if self._is_wall(frm) or self._is_wall(behind):
                    continue
                alive.add(frm)
                queue.append(frm)

        dead: set[Pos] = set()
        for r in range(self.rows):
            for c in range(self.cols):
                p = (r, c)
                if (not self._is_wall(p)) and (p not in alive):
                    dead.add(p)
        return dead

    # ------------------------------------------------------- 玩家可达区域计算

    def _reachable(self, player: Pos, boxes: frozenset[Pos]) -> tuple[set[Pos], Pos]:
        """返回玩家在不推动任何箱子的情况下可达的全部格子，以及规范化坐标。

        规范化坐标取可达集合中字典序最小的格子，用于状态去重。
        """
        seen: set[Pos] = {player}
        queue: deque[Pos] = deque([player])
        norm = player
        while queue:
            cur = queue.popleft()
            if cur < norm:
                norm = cur
            for dr, dc in DIRECTIONS.values():
                nxt = (cur[0] + dr, cur[1] + dc)
                if nxt in seen:
                    continue
                if self._free(nxt, boxes):
                    seen.add(nxt)
                    queue.append(nxt)
        return seen, norm

    # ------------------------------------------------------------- 启发函数

    def _heuristic(self, boxes: frozenset[Pos]) -> int:
        total = 0
        for b in boxes:
            if b in self.targets:
                continue
            best = min(abs(b[0] - t[0]) + abs(b[1] - t[1]) for t in self.targets)
            total += best
        return total

    def _is_goal(self, boxes: frozenset[Pos]) -> bool:
        return boxes == self.targets or boxes.issubset(self.targets)

    def _frozen_deadlock(self, box: Pos, boxes: frozenset[Pos]) -> bool:
        """简单的 2x2 / 墙角冻结死锁检测：箱子若不在目标上且被卡死则剪枝。"""
        if box in self.targets:
            return False
        r, c = box
        up = self._is_wall((r - 1, c))
        down = self._is_wall((r + 1, c))
        left = self._is_wall((r, c - 1))
        right = self._is_wall((r, c + 1))
        # 墙角：上下其一 且 左右其一 都是墙 -> 永远推不动
        if (up or down) and (left or right):
            return True
        return False

    # ----------------------------------------------------------------- 求解

    def solve(self, max_states: int = 2_000_000) -> SolveResult:
        # 合法性预检
        if self.start_player is None:
            return SolveResult(message="缺少玩家起始位置。")
        if not self.targets:
            return SolveResult(message="没有放置任何目标点。")
        if len(self.start_boxes) != len(self.targets):
            return SolveResult(
                message=f"箱子数 ({len(self.start_boxes)}) 与目标数 ({len(self.targets)}) 不相等。"
            )
        # 起始即有箱子在死格 -> 无解
        for b in self.start_boxes:
            if b in self.dead_squares:
                return SolveResult(message="存在箱子位于死格（无法到达任何目标），无解。")

        if self._is_goal(self.start_boxes):
            return SolveResult(moves=[], pushes=0, solved=True, message="初始状态已完成。")

        _, start_norm = self._reachable(self.start_player, self.start_boxes)
        start_state = (self.start_boxes, start_norm)

        # A*：优先队列元素 (f, g, tie, state)
        counter = 0
        open_heap: list[tuple[int, int, int, tuple]] = []
        g0 = 0
        h0 = self._heuristic(self.start_boxes)
        heapq.heappush(open_heap, (g0 + h0, g0, counter, start_state))

        # came_from[state] = (prev_state, box_from, box_to, push_dir)
        came_from: dict[tuple, tuple] = {start_state: None}
        best_g: dict[tuple, int] = {start_state: 0}

        explored = 0
        goal_state = None

        while open_heap:
            f, g, _, state = heapq.heappop(open_heap)
            if g > best_g.get(state, 1 << 30):
                continue
            boxes, _norm = state

            if self._is_goal(boxes):
                goal_state = state
                break

            explored += 1
            if explored > max_states:
                return SolveResult(
                    explored=explored,
                    message=f"超出搜索上限 ({max_states} 状态)，未找到解。",
                )

            # 玩家可达区域决定了能从哪些方位推箱子
            player_for_state = self._player_pos_for(state)
            reach, _ = self._reachable(player_for_state, boxes)

            for box in boxes:
                for d, (dr, dc) in DIRECTIONS.items():
                    push_to = (box[0] + dr, box[1] + dc)
                    stand = (box[0] - dr, box[1] - dc)   # 玩家需站立处
                    # 推动后的位置必须为空
                    if not self._free(push_to, boxes):
                        continue
                    # 玩家必须能到达站立处
                    if stand not in reach:
                        continue
                    # 死格 / 死锁剪枝
                    if push_to in self.dead_squares:
                        continue
                    new_boxes = (boxes - {box}) | {push_to}
                    new_boxes = frozenset(new_boxes)
                    if self._frozen_deadlock(push_to, new_boxes):
                        continue
                    # 推动后玩家位于 box 原位
                    _, new_norm = self._reachable(box, new_boxes)
                    new_state = (new_boxes, new_norm)
                    ng = g + 1
                    if ng < best_g.get(new_state, 1 << 30):
                        best_g[new_state] = ng
                        came_from[new_state] = (state, box, push_to, d)
                        nh = self._heuristic(new_boxes)
                        counter += 1
                        heapq.heappush(open_heap, (ng + nh, ng, counter, new_state))

        if goal_state is None:
            return SolveResult(explored=explored, message="搜索完毕，未找到解。")

        # 还原推动序列
        push_chain: list[tuple] = []
        node = goal_state
        while came_from[node] is not None:
            prev_state, box_from, box_to, push_dir = came_from[node]
            push_chain.append((box_from, box_to, push_dir))
            node = prev_state
        push_chain.reverse()

        moves = self._reconstruct_moves(push_chain)
        return SolveResult(
            moves=moves,
            pushes=len(push_chain),
            explored=explored,
            solved=True,
            message=f"找到解：{len(moves)} 步移动，{len(push_chain)} 次推动，扩展 {explored} 个状态。",
        )

    # --------------------------------------------- 还原玩家移动序列（含寻路）

    def _player_pos_for(self, state: tuple) -> Pos:
        """规范化坐标本身即为可达集合中的一个格子，可作为 BFS 起点。"""
        return state[1]

    def _bfs_path(
        self, start: Pos, goal: Pos, boxes: frozenset[Pos]
    ) -> list[str]:
        """在不推箱子的前提下，求玩家从 start 到 goal 的一条移动序列。"""
        if start == goal:
            return []
        seen = {start}
        # 队列存 (位置, 到达该位置的移动序列)
        queue: deque[tuple[Pos, list[str]]] = deque([(start, [])])
        while queue:
            cur, path = queue.popleft()
            for d, (dr, dc) in DIRECTIONS.items():
                nxt = (cur[0] + dr, cur[1] + dc)
                if nxt in seen:
                    continue
                if not self._free(nxt, boxes):
                    continue
                npath = path + [d]
                if nxt == goal:
                    return npath
                seen.add(nxt)
                queue.append((nxt, npath))
        return []  # 理论上不会发生

    def _reconstruct_moves(self, push_chain: Iterable[tuple]) -> list[str]:
        moves: list[str] = []
        boxes = set(self.start_boxes)
        player = self.start_player
        for box_from, box_to, push_dir in push_chain:
            dr, dc = DIRECTIONS[push_dir]
            stand = (box_from[0] - dr, box_from[1] - dc)
            # 走到推动站位
            walk = self._bfs_path(player, stand, frozenset(boxes))
            moves.extend(walk)
            player = stand
            # 执行推动：玩家进入 box_from，箱子移到 box_to
            moves.append(push_dir)
            boxes.discard(box_from)
            boxes.add(box_to)
            player = box_from
        return moves
