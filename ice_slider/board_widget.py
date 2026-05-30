"""滑冰棋盘绘制与交互控件。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QMouseEvent, QPainter, QPaintEvent, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from board import IceBoard

TOOL_WALL = "wall"
TOOL_ICE = "ice"
TOOL_FLOOR = "floor"
TOOL_START = "start"
TOOL_GOAL = "goal"
TOOL_ERASER = "eraser"

COL_BG = QColor("#0f1720")
COL_GRID = QColor("#243042")
COL_FLOOR = QColor("#27303d")
COL_ICE = QColor("#9fd8ef")
COL_ICE_EDGE = QColor("#6fb9da")
COL_WALL = QColor("#5b6776")
COL_START = QColor("#22c55e")
COL_GOAL = QColor("#ef4444")
COL_PLAYER = QColor("#2563eb")


class IceBoardWidget(QWidget):
    board_changed = Signal()

    def __init__(self, board: IceBoard, parent=None):
        super().__init__(parent)
        self.board = board
        self.tool = TOOL_ICE
        self.editable = True
        self.player_pos = None      # 游玩/播放时玩家当前格
        self.setMinimumSize(200, 200)
        self._dragging = False

    def set_board(self, board: IceBoard) -> None:
        self.board = board
        self.update()

    def set_tool(self, tool: str) -> None:
        self.tool = tool

    def set_editable(self, flag: bool) -> None:
        self.editable = flag

    def set_player(self, pos) -> None:
        self.player_pos = pos
        self.update()

    # ----------------------------------------------------------- 坐标换算

    def _compute_cell(self) -> int:
        if self.board.cols == 0 or self.board.rows == 0:
            return 40
        return max(8, int(min(self.width() / self.board.cols, self.height() / self.board.rows)))

    def _origin(self, cell: int) -> tuple[int, int]:
        return ((self.width() - cell * self.board.cols) // 2,
                (self.height() - cell * self.board.rows) // 2)

    def _cell_at(self, x: int, y: int):
        cell = self._compute_cell()
        ox, oy = self._origin(cell)
        c = (x - ox) // cell
        r = (y - oy) // cell
        if 0 <= r < self.board.rows and 0 <= c < self.board.cols:
            return (int(r), int(c))
        return None

    # ----------------------------------------------------------- 交互

    def mousePressEvent(self, e: QMouseEvent) -> None:
        if not self.editable:
            return
        if e.button() in (Qt.LeftButton, Qt.RightButton):
            self._dragging = True
            self._apply_at(e, erase=e.button() == Qt.RightButton)

    def mouseMoveEvent(self, e: QMouseEvent) -> None:
        if self.editable and self._dragging:
            self._apply_at(e, erase=bool(e.buttons() & Qt.RightButton))

    def mouseReleaseEvent(self, e: QMouseEvent) -> None:
        self._dragging = False

    def _apply_at(self, e: QMouseEvent, erase: bool) -> None:
        pos = self._cell_at(int(e.position().x()), int(e.position().y()))
        if pos is None:
            return
        b = self.board
        if erase or self.tool == TOOL_ERASER:
            b.clear_cell(pos)
        elif self.tool == TOOL_WALL:
            b.set_wall(pos)
        elif self.tool == TOOL_ICE:
            b.set_ice(pos)
        elif self.tool == TOOL_FLOOR:
            b.set_floor(pos)
        elif self.tool == TOOL_START:
            b.set_start(pos)
        elif self.tool == TOOL_GOAL:
            b.set_goal(pos)
        self.board_changed.emit()
        self.update()

    # ----------------------------------------------------------- 绘制

    def paintEvent(self, e: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        cell = self._compute_cell()
        ox, oy = self._origin(cell)
        b = self.board
        p.fillRect(self.rect(), COL_BG)

        for r in range(b.rows):
            for c in range(b.cols):
                x = ox + c * cell
                y = oy + r * cell
                rect = QRectF(x, y, cell, cell)
                pos = (r, c)
                if pos in b.walls:
                    p.fillRect(QRectF(x + 1, y + 1, cell - 2, cell - 2), COL_WALL)
                    continue
                if pos in b.ice:
                    p.fillRect(rect, COL_ICE)
                    # 冰面纹理：浅色斜纹
                    p.setPen(QPen(QColor(255, 255, 255, 120), 1))
                    p.drawLine(QPointF(x + cell * 0.2, y + cell * 0.15),
                               QPointF(x + cell * 0.55, y + cell * 0.15))
                    p.drawLine(QPointF(x + cell * 0.45, y + cell * 0.7),
                               QPointF(x + cell * 0.8, y + cell * 0.7))
                else:
                    p.fillRect(rect, COL_FLOOR)
                p.setPen(QPen(COL_GRID, 1))
                p.drawRect(rect)

        # 终点（红色旗标方框）
        if b.goal is not None:
            r, c = b.goal
            x = ox + c * cell
            y = oy + r * cell
            m = cell * 0.18
            p.setPen(QPen(COL_GOAL, max(2, cell // 12)))
            p.setBrush(Qt.NoBrush)
            p.drawRect(QRectF(x + m, y + m, cell - 2 * m, cell - 2 * m))
            self._draw_flag(p, x, y, cell)

        # 起点（绿色环）
        if b.start is not None:
            r, c = b.start
            x = ox + c * cell
            y = oy + r * cell
            m = cell * 0.22
            p.setPen(QPen(COL_START, max(2, cell // 12)))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QRectF(x + m, y + m, cell - 2 * m, cell - 2 * m))

        # 玩家
        if self.player_pos is not None:
            r, c = self.player_pos
            x = ox + c * cell
            y = oy + r * cell
            m = cell * 0.2
            p.setBrush(QBrush(COL_PLAYER))
            p.setPen(QPen(COL_PLAYER.darker(150), max(2, cell // 14)))
            p.drawEllipse(QRectF(x + m, y + m, cell - 2 * m, cell - 2 * m))

        p.end()

    def _draw_flag(self, p: QPainter, x: float, y: float, cell: float) -> None:
        pole_x = x + cell * 0.42
        top = y + cell * 0.28
        bot = y + cell * 0.72
        p.setPen(QPen(COL_GOAL.darker(130), max(1, int(cell // 18))))
        p.drawLine(QPointF(pole_x, top), QPointF(pole_x, bot))
        flag = QPolygonF([
            QPointF(pole_x, top),
            QPointF(pole_x + cell * 0.22, top + cell * 0.08),
            QPointF(pole_x, top + cell * 0.16),
        ])
        p.setBrush(QBrush(COL_GOAL))
        p.setPen(Qt.NoPen)
        p.drawPolygon(flag)
