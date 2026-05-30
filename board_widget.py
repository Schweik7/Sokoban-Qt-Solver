"""棋盘绘制与交互控件（编辑 + 播放复用）。"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from board import Board

# 工具枚举
TOOL_WALL = "wall"
TOOL_BOX = "box"
TOOL_TARGET = "target"
TOOL_PLAYER = "player"
TOOL_ERASER = "eraser"

# 配色
COL_GRID = QColor("#3a3f4b")
COL_FLOOR = QColor("#2b2f3a")
COL_WALL = QColor("#6b7280")
COL_TARGET = QColor("#f59e0b")
COL_BOX = QColor("#a16207")
COL_BOX_DONE = QColor("#16a34a")
COL_PLAYER = QColor("#3b82f6")


class BoardWidget(QWidget):
    """可绘制棋盘。编辑模式下可点击/拖动放置元素。"""

    board_changed = Signal()

    def __init__(self, board: Board, parent=None):
        super().__init__(parent)
        self.board = board
        self.tool = TOOL_WALL
        self.editable = True
        self.cell = 40
        self.setMinimumSize(200, 200)
        self.setMouseTracking(True)
        self._dragging = False

    def set_board(self, board: Board) -> None:
        self.board = board
        self.updateGeometry()
        self.update()

    def set_tool(self, tool: str) -> None:
        self.tool = tool

    def set_editable(self, flag: bool) -> None:
        self.editable = flag

    # --------------------------------------------------------------- 尺寸

    def _compute_cell(self) -> int:
        if self.board.cols == 0 or self.board.rows == 0:
            return self.cell
        cw = self.width() / self.board.cols
        ch = self.height() / self.board.rows
        return max(8, int(min(cw, ch)))

    def _origin(self, cell: int) -> tuple[int, int]:
        w = cell * self.board.cols
        h = cell * self.board.rows
        return (self.width() - w) // 2, (self.height() - h) // 2

    def _cell_at(self, x: int, y: int):
        cell = self._compute_cell()
        ox, oy = self._origin(cell)
        c = (x - ox) // cell
        r = (y - oy) // cell
        if 0 <= r < self.board.rows and 0 <= c < self.board.cols:
            return (int(r), int(c))
        return None

    # --------------------------------------------------------------- 交互

    def mousePressEvent(self, e: QMouseEvent) -> None:
        if not self.editable:
            return
        if e.button() in (Qt.LeftButton, Qt.RightButton):
            self._dragging = True
            self._apply_at(e, erase=e.button() == Qt.RightButton)

    def mouseMoveEvent(self, e: QMouseEvent) -> None:
        if self.editable and self._dragging:
            erase = bool(e.buttons() & Qt.RightButton)
            self._apply_at(e, erase=erase)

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
        elif self.tool == TOOL_BOX:
            b.set_box(pos)
        elif self.tool == TOOL_TARGET:
            b.set_target(pos)
        elif self.tool == TOOL_PLAYER:
            b.set_player(pos)
        self.board_changed.emit()
        self.update()

    # --------------------------------------------------------------- 绘制

    def paintEvent(self, e: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        cell = self._compute_cell()
        ox, oy = self._origin(cell)
        b = self.board

        # 背景
        p.fillRect(self.rect(), QColor("#1e2129"))

        for r in range(b.rows):
            for c in range(b.cols):
                x = ox + c * cell
                y = oy + r * cell
                rect = QRectF(x, y, cell, cell)
                p.fillRect(rect, COL_FLOOR)
                p.setPen(QPen(COL_GRID, 1))
                p.drawRect(rect)

        # 目标点
        for (r, c) in b.targets:
            x = ox + c * cell
            y = oy + r * cell
            p.setPen(QPen(COL_TARGET, max(2, cell // 12)))
            p.setBrush(Qt.NoBrush)
            m = cell * 0.30
            p.drawEllipse(QRectF(x + m, y + m, cell - 2 * m, cell - 2 * m))

        # 墙
        for (r, c) in b.walls:
            x = ox + c * cell
            y = oy + r * cell
            p.fillRect(QRectF(x + 1, y + 1, cell - 2, cell - 2), COL_WALL)

        # 箱子
        for (r, c) in b.boxes:
            x = ox + c * cell
            y = oy + r * cell
            on_target = (r, c) in b.targets
            color = COL_BOX_DONE if on_target else COL_BOX
            m = cell * 0.12
            box_rect = QRectF(x + m, y + m, cell - 2 * m, cell - 2 * m)
            p.setBrush(QBrush(color))
            p.setPen(QPen(color.darker(140), max(2, cell // 16)))
            p.drawRoundedRect(box_rect, cell * 0.1, cell * 0.1)
            # 交叉纹理
            p.setPen(QPen(color.darker(160), max(1, cell // 24)))
            p.drawLine(box_rect.topLeft(), box_rect.bottomRight())
            p.drawLine(box_rect.topRight(), box_rect.bottomLeft())

        # 玩家
        if b.player is not None:
            r, c = b.player
            x = ox + c * cell
            y = oy + r * cell
            m = cell * 0.18
            p.setBrush(QBrush(COL_PLAYER))
            p.setPen(QPen(COL_PLAYER.darker(150), max(2, cell // 16)))
            p.drawEllipse(QRectF(x + m, y + m, cell - 2 * m, cell - 2 * m))

        p.end()
