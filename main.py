"""推箱子求解器 —— PySide6 (Qt6) GUI 主程序。

功能：
  1. 地图编辑：放置玩家 / 墙 / 箱子 / 目标点，可调整网格尺寸
  2. 关卡库：为地图命名、保存、加载、删除（存于 levels/ 目录）
  3. 关卡游玩：用方向键亲自推箱子，支持撤销 / 重置 / 过关判定
  4. 自动求解：A* 推动搜索（后台线程，不阻塞界面）
  5. 逐步播放解法：单步前进/后退、自动播放、调速、重置
"""

from __future__ import annotations

import sys

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QKeyEvent, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

import levels
from board import Board
from board_widget import (
    TOOL_BOX,
    TOOL_ERASER,
    TOOL_PLAYER,
    TOOL_TARGET,
    TOOL_WALL,
    BoardWidget,
)
from solver import DIRECTIONS, SokobanSolver, SolveResult

MODE_EDIT = "edit"
MODE_MANUAL = "manual"
MODE_SOLUTION = "solution"


# ----------------------------------------------------------------- 求解线程


class SolverWorker(QObject):
    finished = Signal(object)

    def __init__(self, board: Board):
        super().__init__()
        self.board = board

    def run(self) -> None:
        b = self.board
        solver = SokobanSolver(
            rows=b.rows,
            cols=b.cols,
            walls=b.walls,
            targets=b.targets,
            boxes=b.boxes,
            player=b.player,
        )
        result = solver.solve()
        self.finished.emit(result)


# ----------------------------------------------------------------- 主窗口


DEFAULT_LEVEL = """\
########
#      #
# .$@  #
#      #
#  $.  #
#      #
########
"""


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("推箱子求解器 · Sokoban Solver")
        self.resize(1100, 760)

        self.mode = MODE_EDIT
        self.edit_board = Board.from_text(DEFAULT_LEVEL)

        # 播放 / 游玩共用的工作棋盘与初始快照
        self.work_board: Board | None = None
        self.start_snapshot: Board | None = None

        # 解法播放
        self.moves: list[str] = []
        self.move_index = 0

        # 手动游玩历史（用于撤销）：每项 (direction, pushed)
        self.manual_history: list[tuple[str, bool]] = []
        self.manual_won = False

        self._thread: QThread | None = None
        self._worker: SolverWorker | None = None

        self.board_widget = BoardWidget(self.edit_board)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._auto_step)

        self._build_ui()
        self._refresh_level_list()
        self._update_status()

    # ------------------------------------------------------------- UI 构建

    def _build_ui(self) -> None:
        central = QWidget()
        root = QHBoxLayout(central)

        panel = QVBoxLayout()
        panel.setSpacing(7)

        # —— 关卡库 ——
        panel.addWidget(self._section_label("关卡"))
        panel.addWidget(QLabel("关卡名称"))
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("为这张地图起个名字…")
        panel.addWidget(self.name_edit)

        btn_save_lib = QPushButton("💾 保存到关卡库")
        btn_save_lib.clicked.connect(self._save_to_library)
        panel.addWidget(btn_save_lib)

        self.level_list = QListWidget()
        self.level_list.setMaximumHeight(140)
        self.level_list.itemDoubleClicked.connect(lambda _: self._load_from_library(play=False))
        panel.addWidget(self.level_list)

        lib_row = QHBoxLayout()
        btn_edit_lib = QPushButton("编辑")
        btn_edit_lib.clicked.connect(lambda: self._load_from_library(play=False))
        btn_play_lib = QPushButton("游玩")
        btn_play_lib.clicked.connect(lambda: self._load_from_library(play=True))
        btn_del_lib = QPushButton("删除")
        btn_del_lib.clicked.connect(self._delete_from_library)
        lib_row.addWidget(btn_edit_lib)
        lib_row.addWidget(btn_play_lib)
        lib_row.addWidget(btn_del_lib)
        panel.addLayout(lib_row)

        # —— 绘制工具 ——
        panel.addWidget(self._section_label("绘制工具"))
        self.tool_group = QButtonGroup(self)
        tools = [
            ("玩家 (起点)", TOOL_PLAYER),
            ("墙壁", TOOL_WALL),
            ("箱子", TOOL_BOX),
            ("目标点", TOOL_TARGET),
            ("橡皮擦", TOOL_ERASER),
        ]
        for i, (label, tool) in enumerate(tools):
            rb = QRadioButton(label)
            rb.toggled.connect(lambda checked, t=tool: checked and self._set_tool(t))
            if tool == TOOL_WALL:
                rb.setChecked(True)
            self.tool_group.addButton(rb, i)
            panel.addWidget(rb)
        hint = QLabel("左键绘制，右键擦除，可拖动连续绘制")
        hint.setStyleSheet("color:#94a3b8;")
        panel.addWidget(hint)

        # —— 网格尺寸 ——
        panel.addWidget(self._section_label("网格尺寸"))
        size_row = QHBoxLayout()
        self.spin_rows = QSpinBox()
        self.spin_rows.setRange(3, 40)
        self.spin_rows.setValue(self.edit_board.rows)
        self.spin_cols = QSpinBox()
        self.spin_cols.setRange(3, 40)
        self.spin_cols.setValue(self.edit_board.cols)
        size_row.addWidget(QLabel("行"))
        size_row.addWidget(self.spin_rows)
        size_row.addWidget(QLabel("列"))
        size_row.addWidget(self.spin_cols)
        panel.addLayout(size_row)
        size_btn_row = QHBoxLayout()
        btn_resize = QPushButton("应用尺寸")
        btn_resize.clicked.connect(self._apply_resize)
        btn_clear = QPushButton("清空")
        btn_clear.clicked.connect(self._clear_board)
        size_btn_row.addWidget(btn_resize)
        size_btn_row.addWidget(btn_clear)
        panel.addLayout(size_btn_row)

        io_row = QHBoxLayout()
        btn_import = QPushButton("导入文件")
        btn_import.clicked.connect(self._import_file)
        btn_export = QPushButton("导出文件")
        btn_export.clicked.connect(self._export_file)
        io_row.addWidget(btn_import)
        io_row.addWidget(btn_export)
        panel.addLayout(io_row)

        # —— 游玩 ——
        panel.addWidget(self._section_label("游玩"))
        self.btn_manual = QPushButton("🎮 开始游玩")
        self.btn_manual.clicked.connect(self._start_manual)
        panel.addWidget(self.btn_manual)
        manual_row = QHBoxLayout()
        self.btn_undo = QPushButton("↶ 撤销")
        self.btn_undo.clicked.connect(self._manual_undo)
        self.btn_restart = QPushButton("⟲ 重玩")
        self.btn_restart.clicked.connect(self._manual_restart)
        manual_row.addWidget(self.btn_undo)
        manual_row.addWidget(self.btn_restart)
        panel.addLayout(manual_row)
        mhint = QLabel("方向键 / WASD 移动，Ctrl+Z 撤销")
        mhint.setStyleSheet("color:#94a3b8;")
        panel.addWidget(mhint)

        # —— 求解与播放 ——
        panel.addWidget(self._section_label("自动求解与播放"))
        self.btn_solve = QPushButton("▶ 求解")
        self.btn_solve.clicked.connect(self._solve)
        panel.addWidget(self.btn_solve)

        play_row = QHBoxLayout()
        self.btn_prev = QPushButton("⏮ 上一步")
        self.btn_prev.clicked.connect(self._step_back)
        self.btn_next = QPushButton("下一步 ⏭")
        self.btn_next.clicked.connect(self._step_forward)
        play_row.addWidget(self.btn_prev)
        play_row.addWidget(self.btn_next)
        panel.addLayout(play_row)

        play_row2 = QHBoxLayout()
        self.btn_play = QPushButton("⏯ 自动播放")
        self.btn_play.clicked.connect(self._toggle_play)
        self.btn_reset = QPushButton("⟲ 重置")
        self.btn_reset.clicked.connect(self._reset_play)
        play_row2.addWidget(self.btn_play)
        play_row2.addWidget(self.btn_reset)
        panel.addLayout(play_row2)

        speed_row = QHBoxLayout()
        speed_row.addWidget(QLabel("速度"))
        self.speed = QSlider(Qt.Horizontal)
        self.speed.setRange(1, 20)
        self.speed.setValue(5)
        speed_row.addWidget(self.speed)
        panel.addLayout(speed_row)

        self.btn_edit = QPushButton("✎ 返回编辑")
        self.btn_edit.clicked.connect(self._back_to_edit)
        panel.addWidget(self.btn_edit)

        panel.addStretch(1)

        panel_widget = QWidget()
        panel_widget.setLayout(panel)
        scroll = QScrollArea()
        scroll.setWidget(panel_widget)
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(300)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        right = QVBoxLayout()
        right.addWidget(self.board_widget, 1)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet(
            "color:#e2e8f0; background:#11151c; padding:8px; border-radius:6px;"
        )
        right.addWidget(self.status)
        right_widget = QWidget()
        right_widget.setLayout(right)

        root.addWidget(scroll)
        root.addWidget(right_widget, 1)
        self.setCentralWidget(central)

        # 仅保留与游玩/播放无冲突的全局快捷键
        self._add_shortcut("Ctrl+Return", self._solve)
        self._add_shortcut("Ctrl+S", self._save_to_library)

        self._update_controls()

    def _section_label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(
            "font-weight:bold; color:#93c5fd; margin-top:6px; "
            "border-bottom:1px solid #334155;"
        )
        return lbl

    def _add_shortcut(self, seq: str, slot) -> None:
        act = QAction(self)
        act.setShortcut(QKeySequence(seq))
        act.triggered.connect(slot)
        self.addAction(act)

    # ------------------------------------------------------- 键盘（游玩/播放）

    _KEY_DIR = {
        Qt.Key_Up: "U", Qt.Key_W: "U",
        Qt.Key_Down: "D", Qt.Key_S: "D",
        Qt.Key_Left: "L", Qt.Key_A: "L",
        Qt.Key_Right: "R", Qt.Key_D: "R",
    }

    def keyPressEvent(self, e: QKeyEvent) -> None:
        key = e.key()
        if self.mode == MODE_MANUAL:
            if key in self._KEY_DIR:
                self._manual_move(self._KEY_DIR[key])
                return
            if key == Qt.Key_Z and (e.modifiers() & Qt.ControlModifier):
                self._manual_undo()
                return
        elif self.mode == MODE_SOLUTION:
            if key in (Qt.Key_Right, Qt.Key_D):
                self._step_forward(); return
            if key in (Qt.Key_Left, Qt.Key_A):
                self._step_back(); return
            if key == Qt.Key_Space:
                self._toggle_play(); return
        super().keyPressEvent(e)

    # ------------------------------------------------------------- 编辑动作

    def _set_tool(self, tool: str) -> None:
        self.board_widget.set_tool(tool)

    def _apply_resize(self) -> None:
        if self.mode != MODE_EDIT:
            return
        self.edit_board.resize(self.spin_rows.value(), self.spin_cols.value())
        self.board_widget.update()
        self._update_status()

    def _clear_board(self) -> None:
        if self.mode != MODE_EDIT:
            self._back_to_edit()
        self.edit_board.clear_all()
        self.board_widget.update()
        self._update_status()

    # ------------------------------------------------------------- 关卡库

    def _refresh_level_list(self) -> None:
        self.level_list.clear()
        self.level_list.addItems(levels.list_levels())

    def _save_to_library(self) -> None:
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.information(self, "请命名", "请先在“关卡名称”中输入名字。")
            return
        board = self.edit_board if self.mode == MODE_EDIT else self.start_snapshot
        if board is None:
            board = self.edit_board
        if levels.exists(name):
            ret = QMessageBox.question(
                self, "覆盖确认", f"关卡“{name}”已存在，是否覆盖？"
            )
            if ret != QMessageBox.Yes:
                return
        levels.save_level(name, board)
        self._refresh_level_list()
        QMessageBox.information(self, "已保存", f"关卡“{name}”已保存到关卡库。")

    def _selected_level(self) -> str | None:
        item = self.level_list.currentItem()
        return item.text() if item else None

    def _load_from_library(self, play: bool) -> None:
        name = self._selected_level()
        if not name:
            QMessageBox.information(self, "未选择", "请先在列表中选择一个关卡。")
            return
        try:
            display_name, board = levels.load_level(name)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "加载失败", str(exc))
            return
        self.edit_board = board
        self.name_edit.setText(display_name)
        self.spin_rows.setValue(board.rows)
        self.spin_cols.setValue(board.cols)
        self.moves = []
        self._back_to_edit()
        if play:
            self._start_manual()

    def _delete_from_library(self) -> None:
        name = self._selected_level()
        if not name:
            return
        ret = QMessageBox.question(self, "删除确认", f"确定删除关卡“{name}”？")
        if ret != QMessageBox.Yes:
            return
        levels.delete_level(name)
        self._refresh_level_list()

    # ------------------------------------------------------------- 文件导入导出

    def _import_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "导入关卡", "", "文本文件 (*.txt *.sok);;所有文件 (*.*)"
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                self.edit_board = Board.from_text(f.read())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "导入失败", str(exc))
            return
        self._back_to_edit()
        self.spin_rows.setValue(self.edit_board.rows)
        self.spin_cols.setValue(self.edit_board.cols)

    def _export_file(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "导出关卡", "level.txt", "文本文件 (*.txt);;所有文件 (*.*)"
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.edit_board.to_text())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "导出失败", str(exc))

    # ------------------------------------------------------------- 手动游玩

    def _start_manual(self) -> None:
        b = self.edit_board
        if b.player is None:
            QMessageBox.information(self, "无法游玩", "请先放置玩家起点。")
            return
        if not b.boxes or not b.targets:
            QMessageBox.information(self, "无法游玩", "请至少放置一个箱子和一个目标点。")
            return
        self.timer.stop()
        self.mode = MODE_MANUAL
        self.start_snapshot = self.edit_board.copy()
        self.work_board = self.edit_board.copy()
        self.manual_history = []
        self.manual_won = False
        self.board_widget.set_board(self.work_board)
        self.board_widget.set_editable(False)
        self.setFocus()
        self._update_controls()
        self._update_status()

    def _manual_move(self, direction: str) -> None:
        if self.mode != MODE_MANUAL or self.manual_won or self.work_board is None:
            return
        b = self.work_board
        dr, dc = DIRECTIONS[direction]
        pr, pc = b.player
        nxt = (pr + dr, pc + dc)
        if b.walls and nxt in b.walls:
            return
        if not (0 <= nxt[0] < b.rows and 0 <= nxt[1] < b.cols):
            return
        pushed = False
        if nxt in b.boxes:
            beyond = (nxt[0] + dr, nxt[1] + dc)
            if beyond in b.walls or beyond in b.boxes:
                return
            if not (0 <= beyond[0] < b.rows and 0 <= beyond[1] < b.cols):
                return
            b.boxes.discard(nxt)
            b.boxes.add(beyond)
            pushed = True
        b.player = nxt
        self.manual_history.append((direction, pushed))
        self.board_widget.update()
        self._check_win()
        self._update_controls()
        self._update_status()

    def _manual_undo(self) -> None:
        if self.mode != MODE_MANUAL or not self.manual_history or self.work_board is None:
            return
        b = self.work_board
        direction, pushed = self.manual_history.pop()
        dr, dc = DIRECTIONS[direction]
        pr, pc = b.player
        prev = (pr - dr, pc - dc)
        if pushed:
            box_now = (pr + dr, pc + dc)
            b.boxes.discard(box_now)
            b.boxes.add((pr, pc))
        b.player = prev
        self.manual_won = False
        self.board_widget.update()
        self._update_controls()
        self._update_status()

    def _manual_restart(self) -> None:
        if self.mode != MODE_MANUAL or self.start_snapshot is None:
            return
        self.work_board = self.start_snapshot.copy()
        self.manual_history = []
        self.manual_won = False
        self.board_widget.set_board(self.work_board)
        self._update_controls()
        self._update_status()

    def _check_win(self) -> None:
        b = self.work_board
        if b.boxes and b.boxes.issubset(b.targets) and len(b.boxes) == len(b.targets):
            self.manual_won = True
            QMessageBox.information(
                self, "过关！",
                f"恭喜通关！共 {len(self.manual_history)} 步。",
            )

    # ------------------------------------------------------------- 求解

    def _solve(self) -> None:
        if self.mode != MODE_EDIT:
            self._back_to_edit()
        b = self.edit_board
        if b.player is None:
            QMessageBox.information(self, "无法求解", "请先放置玩家起点。")
            return
        if len(b.boxes) != len(b.targets):
            QMessageBox.information(
                self, "无法求解",
                f"箱子数量 ({len(b.boxes)}) 必须等于目标数量 ({len(b.targets)})。",
            )
            return
        if not b.boxes:
            QMessageBox.information(self, "无法求解", "请至少放置一个箱子和目标点。")
            return

        self.btn_solve.setEnabled(False)
        self.btn_solve.setText("求解中…")
        self.status.setText("正在搜索解法，请稍候……")

        self._thread = QThread()
        self._worker = SolverWorker(self.edit_board.copy())
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._on_solved)
        self._worker.finished.connect(self._thread.quit)
        self._thread.start()

    def _on_solved(self, result: SolveResult) -> None:
        self.btn_solve.setEnabled(True)
        self.btn_solve.setText("▶ 求解")
        if not result.solved:
            QMessageBox.information(self, "求解结果", result.message or "未找到解。")
            self.status.setText(result.message)
            return
        self.moves = result.moves
        self.move_index = 0
        self.mode = MODE_SOLUTION
        self.start_snapshot = self.edit_board.copy()
        self.work_board = self.edit_board.copy()
        self.board_widget.set_board(self.work_board)
        self.board_widget.set_editable(False)
        self.setFocus()
        self.status.setText(result.message)
        self._update_controls()
        self._update_status()

    # ------------------------------------------------------------- 解法播放

    def _apply_move(self, board: Board, direction: str) -> None:
        dr, dc = DIRECTIONS[direction]
        pr, pc = board.player
        nxt = (pr + dr, pc + dc)
        if nxt in board.boxes:
            beyond = (nxt[0] + dr, nxt[1] + dc)
            board.boxes.discard(nxt)
            board.boxes.add(beyond)
        board.player = nxt

    def _rebuild_to_index(self) -> None:
        self.work_board = self.start_snapshot.copy()
        for i in range(self.move_index):
            self._apply_move(self.work_board, self.moves[i])
        self.board_widget.set_board(self.work_board)

    def _step_forward(self) -> None:
        if self.mode != MODE_SOLUTION or self.move_index >= len(self.moves):
            return
        self._apply_move(self.work_board, self.moves[self.move_index])
        self.move_index += 1
        self.board_widget.update()
        if self.move_index >= len(self.moves):
            self.timer.stop()
            self.btn_play.setText("⏯ 自动播放")
        self._update_controls()
        self._update_status()

    def _step_back(self) -> None:
        if self.mode != MODE_SOLUTION or self.move_index <= 0:
            return
        self.move_index -= 1
        self._rebuild_to_index()
        self._update_controls()
        self._update_status()

    def _toggle_play(self) -> None:
        if self.mode != MODE_SOLUTION:
            return
        if self.timer.isActive():
            self.timer.stop()
            self.btn_play.setText("⏯ 自动播放")
        else:
            if self.move_index >= len(self.moves):
                self._reset_play()
            self.timer.start(int(1000 / self.speed.value()))
            self.btn_play.setText("⏸ 暂停")

    def _auto_step(self) -> None:
        if self.move_index >= len(self.moves):
            self.timer.stop()
            self.btn_play.setText("⏯ 自动播放")
            return
        self.timer.setInterval(int(1000 / self.speed.value()))
        self._step_forward()

    def _reset_play(self) -> None:
        if self.mode != MODE_SOLUTION:
            return
        self.timer.stop()
        self.btn_play.setText("⏯ 自动播放")
        self.move_index = 0
        self._rebuild_to_index()
        self._update_controls()
        self._update_status()

    # ------------------------------------------------------------- 模式切换

    def _back_to_edit(self) -> None:
        self.timer.stop()
        self.btn_play.setText("⏯ 自动播放")
        self.mode = MODE_EDIT
        self.board_widget.set_board(self.edit_board)
        self.board_widget.set_editable(True)
        self._update_controls()
        self._update_status()

    # ------------------------------------------------------------- 状态刷新

    def _update_controls(self) -> None:
        is_sol = self.mode == MODE_SOLUTION
        is_man = self.mode == MODE_MANUAL
        self.btn_prev.setEnabled(is_sol and self.move_index > 0)
        self.btn_next.setEnabled(is_sol and self.move_index < len(self.moves))
        self.btn_play.setEnabled(is_sol and len(self.moves) > 0)
        self.btn_reset.setEnabled(is_sol)
        self.btn_undo.setEnabled(is_man and bool(self.manual_history))
        self.btn_restart.setEnabled(is_man)
        self.btn_edit.setEnabled(self.mode != MODE_EDIT)
        self.btn_manual.setEnabled(self.mode == MODE_EDIT)
        self.btn_solve.setEnabled(self.mode == MODE_EDIT)

    def _update_status(self) -> None:
        b = self.board_widget.board
        if self.mode == MODE_SOLUTION:
            done = sum(1 for box in b.boxes if box in b.targets)
            extra = "　✅ 已完成！" if (self.move_index >= len(self.moves) and self.moves) else ""
            self.status.setText(
                f"【解法播放】步骤 {self.move_index}/{len(self.moves)}"
                f"　箱子归位 {done}/{len(b.targets)}{extra}"
            )
        elif self.mode == MODE_MANUAL:
            done = sum(1 for box in b.boxes if box in b.targets)
            extra = "　🎉 已通关！" if self.manual_won else ""
            self.status.setText(
                f"【游玩中】步数 {len(self.manual_history)}"
                f"　箱子归位 {done}/{len(b.targets)}{extra}　（方向键移动）"
            )
        else:
            self.status.setText(
                f"【编辑模式】{b.rows}×{b.cols}"
                f"　玩家:{'有' if b.player else '无'}"
                f"　箱子:{len(b.boxes)}　目标:{len(b.targets)}　墙:{len(b.walls)}"
            )


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
