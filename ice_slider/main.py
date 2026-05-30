"""滑冰解谜 —— PySide6 (Qt6) GUI 主程序。

功能：
  1. 地图编辑：放置 起点 / 终点 / 墙 / 冰面 / 普通地面，可调网格尺寸
  2. 关卡库：命名、保存、加载、删除（存于 levels/*.ice）
  3. 亲自游玩：方向键移动，踩到冰面会一路滑到墙边，撤销 / 重玩 / 过关判定
  4. 自动求解：逆向 BFS 求最短滑动序列（后台线程）
  5. 逐步播放：单步 / 自动播放（带滑行动画）/ 调速 / 重置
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
from board import IceBoard
from board_widget import (
    TOOL_ERASER,
    TOOL_FLOOR,
    TOOL_GOAL,
    TOOL_ICE,
    TOOL_START,
    TOOL_WALL,
    IceBoardWidget,
)
from solver import DIRECTIONS, IceSolveResult, IceSolver

MODE_EDIT = "edit"
MODE_MANUAL = "manual"
MODE_SOLUTION = "solution"


class SolverWorker(QObject):
    finished = Signal(object)

    def __init__(self, board: IceBoard):
        super().__init__()
        self.board = board

    def run(self) -> None:
        b = self.board
        solver = IceSolver(b.rows, b.cols, b.walls, b.ice, b.start, b.goal)
        self.finished.emit(solver.solve())


DEFAULT_LEVEL = """\
##########
#@:::::: #
# ##### :#
# :   : :#
# : # : :#
# :::   X#
##########
"""


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("滑冰解谜 · Ice Slider")
        self.resize(1100, 760)

        self.mode = MODE_EDIT
        self.edit_board = IceBoard.from_text(DEFAULT_LEVEL)

        self.engine: IceSolver | None = None        # 当前游玩/播放棋盘的滑行引擎
        self.player_pos = None
        self.manual_history: list = []
        self.manual_won = False

        self.result: IceSolveResult | None = None
        self.sol_index = 0
        self.playing = False

        # 滑行动画
        self.anim_cells: list = []
        self.anim_done_cb = None
        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self._anim_tick)

        self._thread: QThread | None = None
        self._worker: SolverWorker | None = None

        self.widget = IceBoardWidget(self.edit_board)

        self._build_ui()
        self._refresh_level_list()
        self._update_status()

    # ------------------------------------------------------------- UI

    def _build_ui(self) -> None:
        central = QWidget()
        root = QHBoxLayout(central)
        panel = QVBoxLayout()
        panel.setSpacing(7)

        panel.addWidget(self._sec("关卡"))
        panel.addWidget(QLabel("关卡名称"))
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("为这张地图起个名字…")
        panel.addWidget(self.name_edit)
        btn_save_lib = QPushButton("💾 保存到关卡库")
        btn_save_lib.clicked.connect(self._save_to_library)
        panel.addWidget(btn_save_lib)
        self.level_list = QListWidget()
        self.level_list.setMaximumHeight(130)
        self.level_list.itemDoubleClicked.connect(lambda _: self._load_from_library(False))
        panel.addWidget(self.level_list)
        lib_row = QHBoxLayout()
        for text, fn in (("编辑", lambda: self._load_from_library(False)),
                         ("游玩", lambda: self._load_from_library(True)),
                         ("删除", self._delete_from_library)):
            btn = QPushButton(text)
            btn.clicked.connect(fn)
            lib_row.addWidget(btn)
        panel.addLayout(lib_row)

        panel.addWidget(self._sec("绘制工具"))
        self.tool_group = QButtonGroup(self)
        tools = [
            ("起点", TOOL_START),
            ("终点", TOOL_GOAL),
            ("墙壁", TOOL_WALL),
            ("冰面", TOOL_ICE),
            ("普通地面", TOOL_FLOOR),
            ("橡皮擦", TOOL_ERASER),
        ]
        for i, (label, tool) in enumerate(tools):
            rb = QRadioButton(label)
            rb.toggled.connect(lambda checked, t=tool: checked and self.widget.set_tool(t))
            if tool == TOOL_ICE:
                rb.setChecked(True)
            self.tool_group.addButton(rb, i)
            panel.addWidget(rb)
        hint = QLabel("左键绘制，右键擦除，可拖动连续绘制")
        hint.setStyleSheet("color:#94a3b8;")
        panel.addWidget(hint)

        panel.addWidget(self._sec("网格尺寸"))
        size_row = QHBoxLayout()
        self.spin_rows = QSpinBox(); self.spin_rows.setRange(3, 40); self.spin_rows.setValue(self.edit_board.rows)
        self.spin_cols = QSpinBox(); self.spin_cols.setRange(3, 40); self.spin_cols.setValue(self.edit_board.cols)
        size_row.addWidget(QLabel("行")); size_row.addWidget(self.spin_rows)
        size_row.addWidget(QLabel("列")); size_row.addWidget(self.spin_cols)
        panel.addLayout(size_row)
        size_btn = QHBoxLayout()
        btn_resize = QPushButton("应用尺寸"); btn_resize.clicked.connect(self._apply_resize)
        btn_clear = QPushButton("清空"); btn_clear.clicked.connect(self._clear_board)
        size_btn.addWidget(btn_resize); size_btn.addWidget(btn_clear)
        panel.addLayout(size_btn)
        io_row = QHBoxLayout()
        btn_imp = QPushButton("导入文件"); btn_imp.clicked.connect(self._import_file)
        btn_exp = QPushButton("导出文件"); btn_exp.clicked.connect(self._export_file)
        io_row.addWidget(btn_imp); io_row.addWidget(btn_exp)
        panel.addLayout(io_row)

        panel.addWidget(self._sec("游玩"))
        self.btn_manual = QPushButton("🎮 开始游玩")
        self.btn_manual.clicked.connect(self._start_manual)
        panel.addWidget(self.btn_manual)
        manual_row = QHBoxLayout()
        self.btn_undo = QPushButton("↶ 撤销"); self.btn_undo.clicked.connect(self._manual_undo)
        self.btn_restart = QPushButton("⟲ 重玩"); self.btn_restart.clicked.connect(self._manual_restart)
        manual_row.addWidget(self.btn_undo); manual_row.addWidget(self.btn_restart)
        panel.addLayout(manual_row)
        mhint = QLabel("方向键 / WASD 移动，Ctrl+Z 撤销")
        mhint.setStyleSheet("color:#94a3b8;")
        panel.addWidget(mhint)

        panel.addWidget(self._sec("自动求解与播放"))
        self.btn_solve = QPushButton("▶ 求解（逆向 BFS）")
        self.btn_solve.clicked.connect(self._solve)
        panel.addWidget(self.btn_solve)
        play_row = QHBoxLayout()
        self.btn_prev = QPushButton("⏮ 上一步"); self.btn_prev.clicked.connect(self._step_back)
        self.btn_next = QPushButton("下一步 ⏭"); self.btn_next.clicked.connect(self._step_forward)
        play_row.addWidget(self.btn_prev); play_row.addWidget(self.btn_next)
        panel.addLayout(play_row)
        play_row2 = QHBoxLayout()
        self.btn_play = QPushButton("⏯ 自动播放"); self.btn_play.clicked.connect(self._toggle_play)
        self.btn_reset = QPushButton("⟲ 重置"); self.btn_reset.clicked.connect(self._reset_play)
        play_row2.addWidget(self.btn_play); play_row2.addWidget(self.btn_reset)
        panel.addLayout(play_row2)
        speed_row = QHBoxLayout()
        speed_row.addWidget(QLabel("速度"))
        self.speed = QSlider(Qt.Horizontal); self.speed.setRange(1, 20); self.speed.setValue(8)
        speed_row.addWidget(self.speed)
        panel.addLayout(speed_row)
        self.btn_edit = QPushButton("✎ 返回编辑"); self.btn_edit.clicked.connect(self._back_to_edit)
        panel.addWidget(self.btn_edit)

        panel.addStretch(1)
        pw = QWidget(); pw.setLayout(panel)
        scroll = QScrollArea(); scroll.setWidget(pw); scroll.setWidgetResizable(True)
        scroll.setFixedWidth(300); scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        right = QVBoxLayout()
        right.addWidget(self.widget, 1)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color:#e2e8f0; background:#0b1119; padding:8px; border-radius:6px;")
        right.addWidget(self.status)
        rw = QWidget(); rw.setLayout(right)

        root.addWidget(scroll); root.addWidget(rw, 1)
        self.setCentralWidget(central)

        self._add_shortcut("Ctrl+Return", self._solve)
        self._add_shortcut("Ctrl+S", self._save_to_library)
        self._update_controls()

    def _sec(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet("font-weight:bold; color:#7dd3fc; margin-top:6px; border-bottom:1px solid #334155;")
        return lbl

    def _add_shortcut(self, seq: str, slot) -> None:
        act = QAction(self); act.setShortcut(QKeySequence(seq)); act.triggered.connect(slot)
        self.addAction(act)

    # ------------------------------------------------------------- 键盘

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
                self._manual_move(self._KEY_DIR[key]); return
            if key == Qt.Key_Z and (e.modifiers() & Qt.ControlModifier):
                self._manual_undo(); return
        elif self.mode == MODE_SOLUTION:
            if key in (Qt.Key_Right, Qt.Key_D):
                self._step_forward(); return
            if key in (Qt.Key_Left, Qt.Key_A):
                self._step_back(); return
            if key == Qt.Key_Space:
                self._toggle_play(); return
        super().keyPressEvent(e)

    # ------------------------------------------------------------- 编辑

    def _apply_resize(self) -> None:
        if self.mode != MODE_EDIT:
            return
        self.edit_board.resize(self.spin_rows.value(), self.spin_cols.value())
        self.widget.update(); self._update_status()

    def _clear_board(self) -> None:
        if self.mode != MODE_EDIT:
            self._back_to_edit()
        self.edit_board.clear_all()
        self.widget.update(); self._update_status()

    # ------------------------------------------------------------- 关卡库

    def _refresh_level_list(self) -> None:
        self.level_list.clear()
        self.level_list.addItems(levels.list_levels())

    def _save_to_library(self) -> None:
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.information(self, "请命名", "请先输入关卡名称。"); return
        if levels.exists(name):
            if QMessageBox.question(self, "覆盖确认", f"关卡“{name}”已存在，是否覆盖？") != QMessageBox.Yes:
                return
        levels.save_level(name, self.edit_board)
        self._refresh_level_list()
        QMessageBox.information(self, "已保存", f"关卡“{name}”已保存。")

    def _selected_level(self):
        item = self.level_list.currentItem()
        return item.text() if item else None

    def _load_from_library(self, play: bool) -> None:
        name = self._selected_level()
        if not name:
            QMessageBox.information(self, "未选择", "请先选择一个关卡。"); return
        try:
            display, board = levels.load_level(name)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "加载失败", str(exc)); return
        self.edit_board = board
        self.name_edit.setText(display)
        self.spin_rows.setValue(board.rows); self.spin_cols.setValue(board.cols)
        self._back_to_edit()
        if play:
            self._start_manual()

    def _delete_from_library(self) -> None:
        name = self._selected_level()
        if not name:
            return
        if QMessageBox.question(self, "删除确认", f"确定删除关卡“{name}”？") != QMessageBox.Yes:
            return
        levels.delete_level(name); self._refresh_level_list()

    def _import_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入关卡", "", "文本文件 (*.txt *.ice);;所有文件 (*.*)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                self.edit_board = IceBoard.from_text(f.read())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "导入失败", str(exc)); return
        self._back_to_edit()
        self.spin_rows.setValue(self.edit_board.rows); self.spin_cols.setValue(self.edit_board.cols)

    def _export_file(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出关卡", "level.ice", "文本文件 (*.ice *.txt);;所有文件 (*.*)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.edit_board.to_text())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "导出失败", str(exc))

    # ------------------------------------------------------------- 动画

    def _is_animating(self) -> bool:
        return self.anim_timer.isActive()

    def _anim_interval(self) -> int:
        return max(15, int(300 / self.speed.value()))

    def _animate(self, cells: list, on_done=None) -> None:
        self.anim_cells = list(cells)
        self.anim_done_cb = on_done
        self.anim_timer.start(self._anim_interval())
        self._update_controls()

    def _anim_tick(self) -> None:
        if self.anim_cells:
            self.anim_timer.setInterval(self._anim_interval())
            pos = self.anim_cells.pop(0)
            self.widget.set_player(pos)
        else:
            self.anim_timer.stop()
            cb, self.anim_done_cb = self.anim_done_cb, None
            if cb:
                cb()
            self._update_controls()

    # ------------------------------------------------------------- 手动游玩

    def _start_manual(self) -> None:
        b = self.edit_board
        if b.start is None or b.goal is None:
            QMessageBox.information(self, "无法游玩", "请先放置起点和终点。"); return
        self.anim_timer.stop()
        self.mode = MODE_MANUAL
        self.engine = IceSolver(b.rows, b.cols, b.walls, b.ice, b.start, b.goal)
        self.player_pos = b.start
        self.manual_history = []
        self.manual_won = False
        self.widget.set_editable(False)
        self.widget.set_player(self.player_pos)
        self.setFocus()
        self._update_controls(); self._update_status()

    def _manual_move(self, direction: str) -> None:
        if self.mode != MODE_MANUAL or self.manual_won or self._is_animating():
            return
        target = self.engine.slide(self.player_pos, direction)
        if target == self.player_pos:
            return
        cells = self.engine._line_cells(self.player_pos, target, direction)
        self.manual_history.append(self.player_pos)
        self.player_pos = target

        def done():
            self._check_win()
            self._update_status()
        self._animate(cells, done)
        self._update_status()

    def _manual_undo(self) -> None:
        if self.mode != MODE_MANUAL or self._is_animating() or not self.manual_history:
            return
        self.player_pos = self.manual_history.pop()
        self.manual_won = False
        self.widget.set_player(self.player_pos)
        self._update_controls(); self._update_status()

    def _manual_restart(self) -> None:
        if self.mode != MODE_MANUAL or self._is_animating():
            return
        self.player_pos = self.edit_board.start
        self.manual_history = []
        self.manual_won = False
        self.widget.set_player(self.player_pos)
        self._update_controls(); self._update_status()

    def _check_win(self) -> None:
        if self.player_pos == self.edit_board.goal:
            self.manual_won = True
            QMessageBox.information(self, "过关！", f"恭喜到达终点！共 {len(self.manual_history)} 次滑动。")

    # ------------------------------------------------------------- 求解

    def _solve(self) -> None:
        if self.mode != MODE_EDIT:
            self._back_to_edit()
        b = self.edit_board
        if b.start is None or b.goal is None:
            QMessageBox.information(self, "无法求解", "请先放置起点和终点。"); return
        self.btn_solve.setEnabled(False); self.btn_solve.setText("求解中…")
        self.status.setText("正在逆向 BFS 搜索……")
        self._thread = QThread()
        self._worker = SolverWorker(self.edit_board.copy())
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._on_solved)
        self._worker.finished.connect(self._thread.quit)
        self._thread.start()

    def _on_solved(self, result: IceSolveResult) -> None:
        self.btn_solve.setEnabled(True); self.btn_solve.setText("▶ 求解（逆向 BFS）")
        if not result.solved:
            QMessageBox.information(self, "求解结果", result.message or "未找到解。")
            self.status.setText(result.message); return
        b = self.edit_board
        self.result = result
        self.sol_index = 0
        self.mode = MODE_SOLUTION
        self.engine = IceSolver(b.rows, b.cols, b.walls, b.ice, b.start, b.goal)
        self.player_pos = result.stops[0]
        self.widget.set_editable(False)
        self.widget.set_player(self.player_pos)
        self.setFocus()
        self.status.setText(result.message)
        self._update_controls(); self._update_status()

    # ------------------------------------------------------------- 播放

    def _step_forward(self) -> None:
        if self.mode != MODE_SOLUTION or self._is_animating():
            return
        stops = self.result.stops
        if self.sol_index >= len(stops) - 1:
            return
        a = stops[self.sol_index]
        b = stops[self.sol_index + 1]
        d = self.result.directions[self.sol_index]
        cells = self.engine._line_cells(a, b, d)
        self.sol_index += 1
        self.player_pos = b

        def done():
            self._update_status()
            if self.sol_index >= len(stops) - 1:
                self.playing = False
                self.btn_play.setText("⏯ 自动播放")
        self._animate(cells, done)
        self._update_status()

    def _step_back(self) -> None:
        if self.mode != MODE_SOLUTION or self._is_animating() or self.sol_index <= 0:
            return
        self.sol_index -= 1
        self.player_pos = self.result.stops[self.sol_index]
        self.widget.set_player(self.player_pos)
        self._update_controls(); self._update_status()

    def _toggle_play(self) -> None:
        if self.mode != MODE_SOLUTION:
            return
        if self.playing:
            self.playing = False
            self.btn_play.setText("⏯ 自动播放")
            return
        if self.sol_index >= len(self.result.stops) - 1:
            self._reset_play()
        self.playing = True
        self.btn_play.setText("⏸ 暂停")
        self._play_next()

    def _play_next(self) -> None:
        if not self.playing or self.mode != MODE_SOLUTION:
            return
        stops = self.result.stops
        if self.sol_index >= len(stops) - 1:
            self.playing = False
            self.btn_play.setText("⏯ 自动播放")
            return
        a = stops[self.sol_index]
        b = stops[self.sol_index + 1]
        d = self.result.directions[self.sol_index]
        cells = self.engine._line_cells(a, b, d)
        self.sol_index += 1
        self.player_pos = b

        def done():
            self._update_status()
            if self.playing and self.sol_index < len(stops) - 1:
                QTimer.singleShot(self._anim_interval() * 3, self._play_next)
            else:
                self.playing = False
                self.btn_play.setText("⏯ 自动播放")
        self._animate(cells, done)
        self._update_status()

    def _reset_play(self) -> None:
        if self.mode != MODE_SOLUTION or self._is_animating():
            return
        self.playing = False
        self.btn_play.setText("⏯ 自动播放")
        self.sol_index = 0
        self.player_pos = self.result.stops[0]
        self.widget.set_player(self.player_pos)
        self._update_controls(); self._update_status()

    # ------------------------------------------------------------- 模式

    def _back_to_edit(self) -> None:
        self.anim_timer.stop()
        self.playing = False
        self.btn_play.setText("⏯ 自动播放")
        self.mode = MODE_EDIT
        self.widget.set_player(None)
        self.widget.set_board(self.edit_board)
        self.widget.set_editable(True)
        self._update_controls(); self._update_status()

    # ------------------------------------------------------------- 状态

    def _update_controls(self) -> None:
        is_sol = self.mode == MODE_SOLUTION
        is_man = self.mode == MODE_MANUAL
        anim = self._is_animating()
        n = len(self.result.stops) - 1 if self.result else 0
        self.btn_prev.setEnabled(is_sol and not anim and self.sol_index > 0)
        self.btn_next.setEnabled(is_sol and not anim and self.sol_index < n)
        self.btn_play.setEnabled(is_sol and n > 0)
        self.btn_reset.setEnabled(is_sol and not anim)
        self.btn_undo.setEnabled(is_man and not anim and bool(self.manual_history))
        self.btn_restart.setEnabled(is_man and not anim)
        self.btn_edit.setEnabled(self.mode != MODE_EDIT)
        self.btn_manual.setEnabled(self.mode == MODE_EDIT)
        self.btn_solve.setEnabled(self.mode == MODE_EDIT)

    def _update_status(self) -> None:
        b = self.edit_board
        if self.mode == MODE_SOLUTION:
            n = len(self.result.stops) - 1
            extra = "　✅ 已到达终点！" if self.sol_index >= n and n > 0 else ""
            self.status.setText(f"【解法播放】第 {self.sol_index}/{n} 次滑动{extra}")
        elif self.mode == MODE_MANUAL:
            extra = "　🎉 已到达终点！" if self.manual_won else ""
            self.status.setText(f"【游玩中】已滑动 {len(self.manual_history)} 次{extra}　（方向键移动）")
        else:
            self.status.setText(
                f"【编辑模式】{b.rows}×{b.cols}"
                f"　起点:{'有' if b.start else '无'}　终点:{'有' if b.goal else '无'}"
                f"　冰面:{len(b.ice)}　墙:{len(b.walls)}"
            )


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
