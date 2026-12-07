"""Independent frameless Settings sub-window for PulseClick."""

from __future__ import annotations

import webbrowser
from typing import Optional

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QCursor, QGuiApplication, QMouseEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import __app_name__, __version__
from .config import AppConfig
from .icons import render_svg_icon
from .widgets import ModernComboBox, ModernStepper
from .win32_input import set_windows_autostart

TOOLS_HOME_URL = "https://tools.bluen01.ccwu.cc"

SETTINGS_STYLESHEET = """
QFrame#SettingsShell {
    background-color: #F3F5F7;
    border: 1px solid #DCE1E8;
    border-radius: 14px;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
    color: #0F172A;
}
QFrame#Card {
    background-color: #FFFFFF;
    border: 1px solid #E5E7EB;
    border-radius: 12px;
}
QLabel#TitleLbl {
    font-size: 14px;
    font-weight: 700;
    color: #0F172A;
}
QLabel#RowLbl {
    font-size: 13px;
    color: #334155;
}
QLabel#RowLbl:disabled {
    color: #9CA3AF;
}
QPushButton#IconBtn {
    background-color: transparent;
    border: none;
    border-radius: 7px;
    padding: 0px;
}
QPushButton#IconBtn:hover {
    background-color: #EAECEF;
}
QCheckBox {
    spacing: 8px;
    color: #334155;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #CBD5E1;
    background-color: #FFFFFF;
}
QCheckBox::indicator:checked {
    background-color: #10B981;
    border-color: #10B981;
}
QLabel#VersionLbl {
    font-size: 12px;
    color: #9CA3AF;
}
QPushButton#LinkBtn {
    background-color: transparent;
    border: none;
    color: #6B7280;
    font-size: 12px;
    font-weight: 500;
    padding: 2px 4px;
}
QPushButton#LinkBtn:hover {
    color: #10B981;
}
"""


class SettingsWindow(QWidget):
    """Frameless rounded Settings sub-window positioned to the right of MainWindow."""

    hotkey_changed = Signal(str)
    settings_updated = Signal()

    def __init__(self, config: AppConfig, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.config = config
        self._drag_offset: Optional[QPoint] = None
        self._loading = False

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(328)
        self.setStyleSheet(SETTINGS_STYLESHEET)
        self._build_ui()
        self._sync_from_config()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        shell = QFrame()
        shell.setObjectName("SettingsShell")
        outer.addWidget(shell)

        root = QVBoxLayout(shell)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # Title bar
        top = QHBoxLayout()
        gear = QLabel()
        gear.setPixmap(render_svg_icon("settings", "#0F172A", 15).pixmap(15, 15))
        title = QLabel("设置")
        title.setObjectName("TitleLbl")
        btn_close = QPushButton()
        btn_close.setObjectName("IconBtn")
        btn_close.setIcon(render_svg_icon("close", "#64748B", 15))
        btn_close.setFixedSize(28, 28)
        btn_close.clicked.connect(self.hide)
        top.addWidget(gear)
        top.addWidget(title)
        top.addStretch()
        top.addWidget(btn_close)
        root.addLayout(top)

        # Card
        card = QFrame()
        card.setObjectName("Card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(11)

        # 1. Cooldown
        r1 = QHBoxLayout()
        l1 = QLabel("触发冷却间隔")
        l1.setObjectName("RowLbl")
        self.step_cooldown = ModernStepper(
            minimum=0.5, maximum=60.0, step=0.5, decimals=1, value=3.0, suffix="秒"
        )
        self.step_cooldown.setFixedWidth(120)
        self.step_cooldown.valueChanged.connect(self._on_changed)
        r1.addWidget(l1)
        r1.addStretch()
        r1.addWidget(self.step_cooldown)
        lay.addLayout(r1)

        # 2. Trigger mode
        r2 = QHBoxLayout()
        l2 = QLabel("触发模式")
        l2.setObjectName("RowLbl")
        self.combo_trig = ModernComboBox()
        self.combo_trig.addItems(["持续循环（不限次数）", "仅触发 1 次", "指定次数后停止"])
        self.combo_trig.setFixedWidth(164)
        self.combo_trig.currentIndexChanged.connect(self._on_changed)
        r2.addWidget(l2)
        r2.addStretch()
        r2.addWidget(self.combo_trig)
        lay.addLayout(r2)

        # Max triggers row (always visible; disabled unless "指定次数后停止" is selected)
        self.max_row_widget = QWidget()
        r2b = QHBoxLayout(self.max_row_widget)
        r2b.setContentsMargins(0, 0, 0, 0)
        self.max_lbl = QLabel("最大触发次数")
        self.max_lbl.setObjectName("RowLbl")
        self.step_max = ModernStepper(
            minimum=1, maximum=9999, step=1, decimals=0, value=10, suffix="次"
        )
        self.step_max.setFixedWidth(120)
        self.step_max.valueChanged.connect(self._on_changed)
        r2b.addWidget(self.max_lbl)
        r2b.addStretch()
        r2b.addWidget(self.step_max)
        lay.addWidget(self.max_row_widget)

        # 3. Hotkey
        r3 = QHBoxLayout()
        l3 = QLabel("紧急停止快捷键")
        l3.setObjectName("RowLbl")
        self.combo_hotkey = ModernComboBox()
        self.combo_hotkey.setEditable(True)
        self.combo_hotkey.addItems(["F8", "F9", "F10", "F11", "F12", "Ctrl+Shift+S", "Alt+X"])
        self.combo_hotkey.setFixedWidth(134)
        self.combo_hotkey.currentTextChanged.connect(self._on_hotkey_edited)
        r3.addWidget(l3)
        r3.addStretch()
        r3.addWidget(self.combo_hotkey)
        lay.addLayout(r3)

        # 4. Restore cursor toggle
        self.chk_restore = QCheckBox("点击后光标自动归位")
        self.chk_restore.stateChanged.connect(self._on_changed)
        lay.addWidget(self.chk_restore)

        # 5. Auto-start toggle
        self.chk_autostart = QCheckBox("开机自启")
        self.chk_autostart.stateChanged.connect(self._on_autostart_changed)
        lay.addWidget(self.chk_autostart)

        root.addWidget(card)

        # Bottom divider + footer bar
        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setStyleSheet("background-color: #F0F1F3; max-height: 1px; border: none;")
        root.addWidget(divider)

        footer = QHBoxLayout()
        footer.setContentsMargins(2, 0, 2, 0)
        ver_lbl = QLabel(f"{__app_name__} · v{__version__}")
        ver_lbl.setObjectName("VersionLbl")

        self.btn_learn_more = QPushButton("了解更多")
        self.btn_learn_more.setObjectName("LinkBtn")
        self.btn_learn_more.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_learn_more.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.btn_learn_more.setIcon(render_svg_icon("external_link", "#6B7280", 12))
        self.btn_learn_more.clicked.connect(self._on_learn_more)
        self.btn_learn_more.installEventFilter(self)

        footer.addWidget(ver_lbl)
        footer.addStretch()
        footer.addWidget(self.btn_learn_more)
        root.addLayout(footer)

        self.adjustSize()
        self.setFixedSize(self.size())

    def eventFilter(self, obj, event) -> bool:
        if obj is self.btn_learn_more:
            if event.type() == event.Type.Enter:
                self.btn_learn_more.setIcon(render_svg_icon("external_link", "#10B981", 12))
            elif event.type() == event.Type.Leave:
                self.btn_learn_more.setIcon(render_svg_icon("external_link", "#6B7280", 12))
        return super().eventFilter(obj, event)

    def _on_learn_more(self) -> None:
        webbrowser.open(TOOLS_HOME_URL)

    def _sync_from_config(self) -> None:
        self._loading = True
        try:
            self.step_cooldown.setValue(self.config.cooldown, emit=False)
            mode_idx = {"loop": 0, "once": 1, "max": 2}.get(self.config.trigger_mode, 0)
            self.combo_trig.setCurrentIndex(mode_idx)
            self.step_max.setValue(self.config.max_triggers, emit=False)
            is_max = mode_idx == 2
            self.max_lbl.setEnabled(is_max)
            self.step_max.setEnabled(is_max)
            self.combo_hotkey.setCurrentText(self.config.hotkey)
            self.chk_restore.setChecked(self.config.restore_cursor)
            self.chk_autostart.setChecked(self.config.auto_start)
        finally:
            self._loading = False

    def _on_changed(self) -> None:
        if self._loading:
            return
        self.config.cooldown = float(self.step_cooldown.value())
        idx = self.combo_trig.currentIndex()
        self.config.trigger_mode = {0: "loop", 1: "once", 2: "max"}.get(idx, "loop")
        is_max = idx == 2
        self.max_lbl.setEnabled(is_max)
        self.step_max.setEnabled(is_max)
        self.config.max_triggers = self.step_max.intValue()
        self.config.restore_cursor = self.chk_restore.isChecked()
        self.config.save()
        self.settings_updated.emit()

    def _on_hotkey_edited(self, text: str) -> None:
        if self._loading:
            return
        cleaned = text.strip()
        if not cleaned:
            return
        self.config.hotkey = cleaned
        self.config.save()
        self.hotkey_changed.emit(cleaned)

    def _on_autostart_changed(self) -> None:
        if self._loading:
            return
        enabled = self.chk_autostart.isChecked()
        self.config.auto_start = enabled
        set_windows_autostart(enabled)
        self.config.save()

    def position_next_to(self, main_win: QWidget) -> None:
        """Position cleanly to the right of main_win without overlapping."""
        self.adjustSize()
        geo = main_win.frameGeometry()
        x = geo.right() + 12
        y = geo.top()
        screen = main_win.screen() or QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            if x + self.width() > avail.right():
                x = max(avail.left(), geo.left() - self.width() - 12)
            if y + self.height() > avail.bottom():
                y = max(avail.top(), avail.bottom() - self.height())
        self.move(x, y)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() <= 44:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_offset = None
