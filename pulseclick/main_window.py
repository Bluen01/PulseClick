"""Compact IdleMeter-style vertical main window, worker thread, and tray for PulseClick."""

from __future__ import annotations

import threading
import time
from typing import Optional

from PySide6.QtCore import QAbstractNativeEventFilter, QByteArray, QPoint, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QCloseEvent, QMouseEvent
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSlider,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from . import __app_name__, __app_subtitle__
from .config import AppConfig
from .detector import DetectionEngine, TriggerGuard, capture_region_rgb
from .icons import create_app_icon, render_svg_icon
from .overlay import OverlayResult, ScreenOverlay
from .settings_window import SettingsWindow
from .widgets import ModernStepper
from .win32_input import (
    WM_HOTKEY,
    register_global_hotkey,
    set_window_topmost,
    silent_click,
    unregister_global_hotkey,
)

HOTKEY_ID = 0x5043  # 'PC'

STYLESHEET = """
QFrame#RootShell {
    background-color: #F3F5F7;
    border: 1px solid #DCE1E8;
    border-radius: 16px;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
    color: #0F172A;
}
QFrame#Card {
    background-color: #FFFFFF;
    border: 1px solid #E5E7EB;
    border-radius: 12px;
}
QLabel#BrandTitle {
    font-size: 15px;
    font-weight: 700;
    color: #0F172A;
}
QLabel#CountIdle {
    font-size: 46px;
    font-weight: 800;
    color: #0F172A;
}
QLabel#CountActive {
    font-size: 46px;
    font-weight: 800;
    color: #10B981;
}
QLabel#StatusHint {
    font-size: 12px;
    color: #64748B;
}
QLabel#RowTitle {
    font-size: 13px;
    font-weight: 600;
    color: #1E293B;
}
QLabel#RowMeta {
    font-family: "Consolas", "Microsoft YaHei UI", monospace;
    font-size: 12px;
    color: #64748B;
}
QPushButton#TitleIconBtn {
    background-color: transparent;
    border: none;
    border-radius: 7px;
    padding: 0px;
}
QPushButton#TitleIconBtn:hover {
    background-color: #EAECEF;
}
QPushButton#PillBtn {
    background-color: #F1F5F9;
    color: #0F172A;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
    padding: 4px 12px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#PillBtn:hover {
    background-color: #E2E8F0;
}
QPushButton#PillBtn:disabled {
    color: #94A3B8;
}
QFrame#SegTrack {
    background-color: #F3F4F6;
    border-radius: 10px;
}
QPushButton#SegBtn {
    background-color: transparent;
    color: #6B7280;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 5px 6px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#SegBtn:hover:!checked {
    color: #111827;
}
QPushButton#SegBtn:checked {
    background-color: #FFFFFF;
    color: #10B981;
    border: 1px solid #E5E7EB;
    font-weight: 700;
}
QPushButton#PrimaryStartBtn {
    background-color: #10B981;
    color: #FFFFFF;
    border: none;
    border-radius: 12px;
    font-size: 14px;
    font-weight: 700;
}
QPushButton#PrimaryStartBtn:hover {
    background-color: #059669;
}
QPushButton#PrimaryStopBtn {
    background-color: #0F172A;
    color: #FFFFFF;
    border: none;
    border-radius: 12px;
    font-size: 14px;
    font-weight: 700;
}
QPushButton#PrimaryStopBtn:hover {
    background-color: #1E293B;
}
QSlider::groove:horizontal {
    height: 5px;
    background: #E2E8F0;
    border-radius: 2px;
}
QSlider::sub-page:horizontal {
    background: #10B981;
    border-radius: 2px;
}
QSlider::handle:horizontal {
    background: #FFFFFF;
    border: 2px solid #10B981;
    width: 13px;
    height: 13px;
    margin: -5px 0;
    border-radius: 7px;
}
QSpinBox {
    background-color: #F8FAFC;
    border: 1px solid #CBD5E1;
    border-radius: 7px;
    padding: 3px 6px;
    color: #0F172A;
}
QSpinBox:focus {
    border-color: #10B981;
}
"""


class HotkeyNativeFilter(QAbstractNativeEventFilter):
    """Listens for Windows WM_HOTKEY messages."""

    def __init__(self, callback) -> None:
        super().__init__()
        self.callback = callback

    def nativeEventFilter(self, eventType: QByteArray, message: int):
        if eventType == b"windows_generic_MSG":
            import ctypes.wintypes

            msg = ctypes.wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self.callback()
                return True, 0
        return False, 0


class MonitorWorker(QThread):
    """Background screen monitoring and silent-click worker."""

    status_updated = Signal(str)
    triggered = Signal(int)
    finished_monitoring = Signal(str)

    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self.config = AppConfig(**vars(config))
        self._stop_event = threading.Event()

    def request_stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        engine = DetectionEngine(self.config)
        guard = TriggerGuard(self.config)
        bbox = tuple(self.config.detect_area)
        click_x, click_y = self.config.click_pos
        stop_reason = f"待机中 · 按 {self.config.hotkey} 快速启停"

        self.status_updated.emit("监控中 · 正在采样")

        while not self._stop_event.is_set():
            try:
                frame = capture_region_rgb(bbox)
                now = time.monotonic()
                res = engine.evaluate(frame, now=now)

                if res.triggered:
                    if guard.can_trigger(now=now):
                        self.status_updated.emit("触发点击中...")
                        silent_click(
                            click_x,
                            click_y,
                            pre_delay=self.config.pre_click_delay,
                            restore_cursor=self.config.restore_cursor,
                        )
                        should_stop = guard.record_trigger(now=now)
                        self.triggered.emit(guard.trigger_count)
                        if should_stop:
                            stop_reason = (
                                f"已完成触发 · 按 {self.config.hotkey} 再次启动"
                            )
                            break
                        engine.reset_after_trigger()
                        self.status_updated.emit(f"冷却中 · {self.config.cooldown:.1f}s")
                    else:
                        rem = max(
                            0.0,
                            self.config.cooldown - (now - (guard.last_trigger_time or now)),
                        )
                        self.status_updated.emit(f"冷却中 · 剩余 {rem:.1f}s")
                else:
                    if guard.last_trigger_time is not None and (
                        now - guard.last_trigger_time
                    ) < self.config.cooldown:
                        rem = max(0.0, self.config.cooldown - (now - guard.last_trigger_time))
                        self.status_updated.emit(f"冷却中 · 剩余 {rem:.1f}s")
                    else:
                        self.status_updated.emit(f"监控中 · {res.metric_label}")

            except Exception as exc:
                self.status_updated.emit(f"异常: {exc}")

            self._stop_event.wait(self.config.scan_interval)

        self.finished_monitoring.emit(stop_reason)


class MainWindow(QMainWindow):
    """Compact 360x520 frameless vertical card window for PulseClick."""

    def __init__(self) -> None:
        super().__init__()
        self.config = AppConfig.load()
        self.worker: Optional[MonitorWorker] = None
        self.overlay: Optional[ScreenOverlay] = None
        self.settings_win: Optional[SettingsWindow] = None
        self.trigger_count: int = 0
        self._force_quit = False
        self._drag_offset: Optional[QPoint] = None
        self._loading = False

        self.setWindowTitle(f"{__app_name__} · {__app_subtitle__}")
        self.setWindowIcon(create_app_icon(active=False))
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(360, 520)

        self._build_ui()
        self._build_tray()
        self._load_config_to_ui()
        self._install_hotkey()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self.config.always_on_top:
            set_window_topmost(int(self.winId()), True)

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        shell = QFrame(self)
        shell.setObjectName("RootShell")
        shell.setStyleSheet(STYLESHEET)
        self.setCentralWidget(shell)

        root = QVBoxLayout(shell)
        root.setContentsMargins(16, 12, 16, 16)
        root.setSpacing(12)

        # Top Title Bar
        title_bar = QHBoxLayout()
        title_bar.setSpacing(6)
        brand_icon = QLabel()
        brand_icon.setPixmap(render_svg_icon("pulse", "#10B981", 18).pixmap(18, 18))
        brand_lbl = QLabel(__app_name__)
        brand_lbl.setObjectName("BrandTitle")

        self.btn_pin = self._make_title_btn("pin", "窗口置顶", self._on_toggle_pin)
        self.btn_settings = self._make_title_btn("settings", "设置", self._on_open_settings)
        self.btn_min = self._make_title_btn("minus", "最小化", self._on_minimize)
        self.btn_close = self._make_title_btn("close", "关闭至托盘", self.close)

        title_bar.addWidget(brand_icon)
        title_bar.addWidget(brand_lbl)
        title_bar.addStretch()
        title_bar.addWidget(self.btn_pin)
        title_bar.addWidget(self.btn_settings)
        title_bar.addWidget(self.btn_min)
        title_bar.addWidget(self.btn_close)
        root.addLayout(title_bar)

        # Card 1: Hero Trigger Count Card
        hero_card = self._make_card()
        hero_lay = QVBoxLayout(hero_card)
        hero_lay.setContentsMargins(16, 22, 16, 20)
        hero_lay.setSpacing(6)

        self.count_lbl = QLabel("0")
        self.count_lbl.setObjectName("CountIdle")
        self.count_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.status_hint_lbl = QLabel(f"待机中 · 按 {self.config.hotkey} 快速启停")
        self.status_hint_lbl.setObjectName("StatusHint")
        self.status_hint_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        hero_lay.addWidget(self.count_lbl)
        hero_lay.addWidget(self.status_hint_lbl)
        root.addWidget(hero_card)

        # Card 2: Region & Click Target Card
        coord_card = self._make_card()
        coord_lay = QVBoxLayout(coord_card)
        coord_lay.setContentsMargins(14, 12, 14, 12)
        coord_lay.setSpacing(10)

        # Row 1: Monitor Region
        r1 = QHBoxLayout()
        r1.setSpacing(8)
        ic_crop = QLabel()
        ic_crop.setPixmap(render_svg_icon("crop", "#475569", 15).pixmap(15, 15))
        t_crop = QLabel("监控区域")
        t_crop.setObjectName("RowTitle")
        self.detect_area_lbl = QLabel("未框选")
        self.detect_area_lbl.setObjectName("RowMeta")
        self.btn_select_detect = QPushButton("框选")
        self.btn_select_detect.setObjectName("PillBtn")
        self.btn_select_detect.clicked.connect(self._on_select_detect_area)
        r1.addWidget(ic_crop)
        r1.addWidget(t_crop)
        r1.addStretch()
        r1.addWidget(self.detect_area_lbl)
        r1.addWidget(self.btn_select_detect)
        coord_lay.addLayout(r1)

        # Divider
        div = QFrame()
        div.setFrameShape(QFrame.Shape.HLine)
        div.setStyleSheet("background-color: #F1F5F9; max-height: 1px; border: none;")
        coord_lay.addWidget(div)

        # Row 2: Click Target
        r2 = QHBoxLayout()
        r2.setSpacing(8)
        ic_cross = QLabel()
        ic_cross.setPixmap(render_svg_icon("crosshair", "#475569", 15).pixmap(15, 15))
        t_cross = QLabel("点击位置")
        t_cross.setObjectName("RowTitle")
        self.click_pos_lbl = QLabel("未选取")
        self.click_pos_lbl.setObjectName("RowMeta")
        self.btn_select_click = QPushButton("选取")
        self.btn_select_click.setObjectName("PillBtn")
        self.btn_select_click.clicked.connect(self._on_select_click_target)
        r2.addWidget(ic_cross)
        r2.addWidget(t_cross)
        r2.addStretch()
        r2.addWidget(self.click_pos_lbl)
        r2.addWidget(self.btn_select_click)
        coord_lay.addLayout(r2)
        root.addWidget(coord_card)

        # Card 3: Compact Detection Mode Card
        mode_card = self._make_card()
        mode_lay = QVBoxLayout(mode_card)
        mode_lay.setContentsMargins(14, 12, 14, 12)
        mode_lay.setSpacing(12)

        seg_track = QFrame()
        seg_track.setObjectName("SegTrack")
        seg_row = QHBoxLayout(seg_track)
        seg_row.setContentsMargins(3, 3, 3, 3)
        seg_row.setSpacing(3)
        self.mode_group = QButtonGroup(self)
        self.btn_mode_motion = self._make_seg_btn("画面变化")
        self.btn_mode_color = self._make_seg_btn("指定颜色")
        self.btn_mode_static = self._make_seg_btn("画面静止")
        for idx, btn in enumerate((self.btn_mode_motion, self.btn_mode_color, self.btn_mode_static)):
            self.mode_group.addButton(btn, idx)
            seg_row.addWidget(btn, 1)
        self.mode_group.idClicked.connect(self._on_mode_changed)
        mode_lay.addWidget(seg_track)

        self.mode_stack = QStackedWidget()
        self.mode_stack.setFixedHeight(34)
        self.mode_stack.addWidget(self._build_motion_row())
        self.mode_stack.addWidget(self._build_color_row())
        self.mode_stack.addWidget(self._build_static_row())
        mode_lay.addWidget(self.mode_stack)
        root.addWidget(mode_card)

        root.addStretch()

        # Bottom Primary Action Button (44px)
        self.btn_start_stop = QPushButton(f"开始监控 ({self.config.hotkey})")
        self.btn_start_stop.setObjectName("PrimaryStartBtn")
        self.btn_start_stop.setFixedHeight(44)
        self.btn_start_stop.clicked.connect(self._on_toggle_monitoring)
        root.addWidget(self.btn_start_stop)

    def _build_motion_row(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        lbl = QLabel("变化灵敏度")
        lbl.setObjectName("RowTitle")
        self.slider_motion = QSlider(Qt.Orientation.Horizontal)
        self.slider_motion.setRange(1, 80)
        self.slider_motion.valueChanged.connect(self._on_motion_slider)
        self.motion_val_lbl = QLabel("15%")
        self.motion_val_lbl.setObjectName("RowMeta")
        self.motion_val_lbl.setFixedWidth(34)
        self.motion_val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        lay.addWidget(lbl)
        lay.addWidget(self.slider_motion, 1)
        lay.addWidget(self.motion_val_lbl)
        return w

    def _build_color_row(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        self.color_swatch = QLabel()
        self.color_swatch.setFixedSize(22, 22)

        self.btn_eyedropper = QPushButton("吸管")
        self.btn_eyedropper.setObjectName("PillBtn")
        self.btn_eyedropper.setIcon(render_svg_icon("eyedropper", "#10B981", 13))
        self.btn_eyedropper.clicked.connect(self._on_pick_color)

        tol_lbl = QLabel("容差")
        tol_lbl.setObjectName("RowTitle")
        self.step_tol = ModernStepper(minimum=5, maximum=120, step=5, decimals=0, value=45)
        self.step_tol.setFixedWidth(104)
        self.step_tol.valueChanged.connect(self._save_ui_to_config)

        lay.addWidget(self.color_swatch)
        lay.addWidget(self.btn_eyedropper)
        lay.addStretch()
        lay.addWidget(tol_lbl)
        lay.addWidget(self.step_tol)
        return w

    def _build_static_row(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        lbl = QLabel("静止时长")
        lbl.setObjectName("RowTitle")
        self.step_static_sec = ModernStepper(
            minimum=5, maximum=300, step=5, decimals=0, value=15, suffix="秒"
        )
        self.step_static_sec.setFixedWidth(122)
        self.step_static_sec.valueChanged.connect(self._save_ui_to_config)

        lay.addWidget(lbl)
        lay.addStretch()
        lay.addWidget(self.step_static_sec)
        return w

    def _make_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        return card

    def _make_title_btn(self, icon_name: str, tooltip: str, handler) -> QPushButton:
        btn = QPushButton()
        btn.setObjectName("TitleIconBtn")
        btn.setToolTip(tooltip)
        btn.setFixedSize(28, 28)
        btn.setIcon(render_svg_icon(icon_name, "#64748B", 15))
        btn.clicked.connect(handler)
        return btn

    def _make_seg_btn(self, text: str) -> QPushButton:
        btn = QPushButton(text)
        btn.setObjectName("SegBtn")
        btn.setCheckable(True)
        return btn

    # ------------------------------------------------------------------
    # Window Dragging & Pin / Settings / Tray
    # ------------------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() <= 48:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_offset = None

    def _on_toggle_pin(self) -> None:
        self.config.always_on_top = not self.config.always_on_top
        self.config.save()
        self._apply_pin_state()

    def _apply_pin_state(self) -> None:
        pinned = self.config.always_on_top
        color = "#10B981" if pinned else "#64748B"
        self.btn_pin.setIcon(render_svg_icon("pin", color, 15))
        if pinned:
            self.btn_pin.setStyleSheet(
                "QPushButton#TitleIconBtn { background-color: #ECFDF5; border-radius: 7px; }"
                "QPushButton#TitleIconBtn:hover { background-color: #D1FAE5; }"
            )
        else:
            self.btn_pin.setStyleSheet("")
        set_window_topmost(int(self.winId()), pinned)
        if self.settings_win is not None and self.settings_win.isVisible():
            set_window_topmost(int(self.settings_win.winId()), pinned)

    def _on_open_settings(self) -> None:
        if self.settings_win is None:
            self.settings_win = SettingsWindow(self.config, parent=None)
            self.settings_win.hotkey_changed.connect(self._on_hotkey_changed)
            self.settings_win.settings_updated.connect(self._on_settings_updated)
        if self.settings_win.isVisible():
            self.settings_win.hide()
            return
        self.settings_win._sync_from_config()
        self.settings_win.position_next_to(self)
        self.settings_win.show()
        set_window_topmost(int(self.settings_win.winId()), self.config.always_on_top)
        self.settings_win.raise_()
        self.settings_win.activateWindow()

    def _on_minimize(self) -> None:
        if self.config.minimize_to_tray and self.tray_icon.isVisible():
            self.hide()
        else:
            self.showMinimized()

    def _build_tray(self) -> None:
        self.tray_icon = QSystemTrayIcon(create_app_icon(active=False), self)
        self.tray_icon.setToolTip(f"{__app_name__} - {__app_subtitle__}")

        menu = QMenu(self)
        act_show = QAction("显示主窗口", self)
        act_show.triggered.connect(self._restore_from_tray)
        self.tray_toggle_act = QAction("开始监控", self)
        self.tray_toggle_act.triggered.connect(self._on_toggle_monitoring)
        act_quit = QAction("彻底退出", self)
        act_quit.triggered.connect(self._quit_app)

        menu.addAction(act_show)
        menu.addAction(self.tray_toggle_act)
        menu.addSeparator()
        menu.addAction(act_quit)

        self.tray_icon.setContextMenu(menu)
        self.tray_icon.activated.connect(self._on_tray_activated)
        self.tray_icon.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.DoubleClick,
            QSystemTrayIcon.ActivationReason.Trigger,
        ):
            self._restore_from_tray()

    def _restore_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _quit_app(self) -> None:
        self._force_quit = True
        if self.overlay is not None:
            self.overlay.close_all()
            self.overlay = None
        if self.settings_win is not None:
            self.settings_win.close()
        self._stop_monitoring()
        unregister_global_hotkey(int(self.winId()), HOTKEY_ID)
        self.tray_icon.hide()
        QApplication.quit()

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._force_quit and self.config.minimize_to_tray and self.tray_icon.isVisible():
            event.ignore()
            if self.settings_win is not None:
                self.settings_win.hide()
            self.hide()
            return
        if self.overlay is not None:
            self.overlay.close_all()
            self.overlay = None
        if self.settings_win is not None:
            self.settings_win.close()
        self._stop_monitoring()
        unregister_global_hotkey(int(self.winId()), HOTKEY_ID)
        self.tray_icon.hide()
        super().closeEvent(event)

    # ------------------------------------------------------------------
    # Global Hotkey
    # ------------------------------------------------------------------

    def _install_hotkey(self) -> None:
        app = QApplication.instance()
        if app is not None and not hasattr(self, "_native_filter"):
            self._native_filter = HotkeyNativeFilter(self._on_global_hotkey)
            app.installNativeEventFilter(self._native_filter)
        self._register_current_hotkey()

    def _register_current_hotkey(self) -> None:
        hwnd = int(self.winId())
        unregister_global_hotkey(hwnd, HOTKEY_ID)
        register_global_hotkey(hwnd, HOTKEY_ID, self.config.hotkey)
        self._refresh_hotkey_labels()

    def _on_hotkey_changed(self, _hotkey: str) -> None:
        self._register_current_hotkey()

    def _on_settings_updated(self) -> None:
        self._refresh_hotkey_labels()

    def _on_global_hotkey(self) -> None:
        self._on_toggle_monitoring()

    def _refresh_hotkey_labels(self) -> None:
        hk = self.config.hotkey
        running = self.worker is not None and self.worker.isRunning()
        if running:
            self.btn_start_stop.setText(f"停止监控 ({hk})")
        else:
            self.btn_start_stop.setText(f"开始监控 ({hk})")
            self.status_hint_lbl.setText(f"待机中 · 按 {hk} 快速启停")

    # ------------------------------------------------------------------
    # Config Sync & Display
    # ------------------------------------------------------------------

    def _load_config_to_ui(self) -> None:
        self._loading = True
        try:
            self._refresh_coord_labels()
            mode_idx = {"motion": 0, "color": 1, "static": 2}.get(self.config.mode, 0)
            self.mode_group.button(mode_idx).setChecked(True)
            self.mode_stack.setCurrentIndex(mode_idx)

            self.slider_motion.setValue(int(round(self.config.motion_threshold)))
            self.motion_val_lbl.setText(f"{self.slider_motion.value()}%")

            self._update_color_display(tuple(self.config.color_rgb))
            self.step_tol.setValue(self.config.color_tolerance, emit=False)
            self.step_static_sec.setValue(self.config.static_duration, emit=False)

            pin_color = "#10B981" if self.config.always_on_top else "#64748B"
            self.btn_pin.setIcon(render_svg_icon("pin", pin_color, 15))
            if self.config.always_on_top:
                self.btn_pin.setStyleSheet(
                    "QPushButton#TitleIconBtn { background-color: #ECFDF5; border-radius: 7px; }"
                    "QPushButton#TitleIconBtn:hover { background-color: #D1FAE5; }"
                )
            else:
                self.btn_pin.setStyleSheet("")
            self._refresh_hotkey_labels()
        finally:
            self._loading = False

    def _save_ui_to_config(self) -> None:
        if self._loading:
            return
        idx = self.mode_group.checkedId()
        self.config.mode = {0: "motion", 1: "color", 2: "static"}.get(idx, "motion")
        self.config.motion_threshold = float(self.slider_motion.value())
        self.config.color_tolerance = self.step_tol.intValue()
        self.config.static_duration = self.step_static_sec.intValue()
        self.config.save()

    def _refresh_coord_labels(self) -> None:
        if self.config.detect_area:
            x1, y1, x2, y2 = self.config.detect_area
            self.detect_area_lbl.setText(f"{x2 - x1}×{y2 - y1}")
        else:
            self.detect_area_lbl.setText("未框选")

        if self.config.click_pos:
            cx, cy = self.config.click_pos
            self.click_pos_lbl.setText(f"{cx}, {cy}")
        else:
            self.click_pos_lbl.setText("未选取")

    def _update_color_display(self, rgb: tuple[int, int, int]) -> None:
        r, g, b = rgb
        self.color_swatch.setStyleSheet(
            f"background-color: rgb({r},{g},{b}); border:1px solid #CBD5E1; border-radius:6px;"
        )

    # ------------------------------------------------------------------
    # Fullscreen Overlay Selection
    # ------------------------------------------------------------------

    def _launch_overlay(self, mode: str, banner: str) -> None:
        if self.overlay is not None:
            self.overlay.close_all()
            self.overlay = None
        if self.settings_win is not None and self.settings_win.isVisible():
            self.settings_win.hide()
        try:
            self.overlay = ScreenOverlay(mode=mode, banner_text=banner, parent=self)
            self.overlay.finished.connect(self._on_overlay_finished)
            self.overlay.start()
            QTimer.singleShot(50, self._hide_if_overlay_active)
        except Exception:
            if self.overlay is not None:
                self.overlay.close_all()
                self.overlay = None
            self.showNormal()
            self.raise_()
            self.activateWindow()

    def _hide_if_overlay_active(self) -> None:
        if self.overlay is not None and self.overlay.panes:
            self.hide()

    def _on_overlay_finished(self, result: OverlayResult) -> None:
        mode = self.overlay.mode if self.overlay is not None else None
        self.overlay = None
        self.showNormal()
        self.raise_()
        self.activateWindow()

        if result.cancelled:
            return
        if mode == "region" and result.region is not None:
            self.config.detect_area = list(result.region)
            self._refresh_coord_labels()
            self.config.save()
        elif mode == "click" and result.point is not None:
            self.config.click_pos = list(result.point)
            self.config.click_area = list(result.region) if result.region is not None else None
            self._refresh_coord_labels()
            self.config.save()
        elif mode == "color" and result.color_rgb is not None:
            self.config.color_rgb = [int(c) for c in result.color_rgb]
            self._update_color_display(result.color_rgb)
            self.config.save()

    def _on_select_detect_area(self) -> None:
        self._launch_overlay(
            "region",
            "拖拽框选【监控区域】 · 松开确认 · 按 Esc 或右键取消",
        )

    def _on_select_click_target(self) -> None:
        self._launch_overlay(
            "click",
            "点击选定【点击位置】或拖拽框选区域中心 · 按 Esc 或右键取消",
        )

    def _on_pick_color(self) -> None:
        self._launch_overlay(
            "color",
            "移动鼠标预览像素颜色，左键取色 · 按 Esc 或右键取消",
        )

    # ------------------------------------------------------------------
    # Mode & Monitoring Controls
    # ------------------------------------------------------------------

    def _on_mode_changed(self, idx: int) -> None:
        self.mode_stack.setCurrentIndex(idx)
        self._save_ui_to_config()

    def _on_motion_slider(self, val: int) -> None:
        self.motion_val_lbl.setText(f"{val}%")
        self._save_ui_to_config()

    def _on_toggle_monitoring(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            self._stop_monitoring()
        else:
            self._start_monitoring()

    def _start_monitoring(self) -> None:
        if not self.config.detect_area:
            self._restore_from_tray()
            QMessageBox.warning(self, "提示", "请先框选监控区域。")
            return
        if not self.config.click_pos:
            self._restore_from_tray()
            QMessageBox.warning(self, "提示", "请先选取点击位置。")
            return

        self._save_ui_to_config()
        self.trigger_count = 0
        self.count_lbl.setText("0")

        self.worker = MonitorWorker(self.config)
        self.worker.status_updated.connect(self.status_hint_lbl.setText)
        self.worker.triggered.connect(self._on_worker_triggered)
        self.worker.finished_monitoring.connect(self._on_worker_finished)
        self.worker.start()

        self._set_running_ui(True)

    def _stop_monitoring(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.worker.request_stop()
            self.worker.wait(1500)
        self._set_running_ui(False)
        self.status_hint_lbl.setText(f"待机中 · 按 {self.config.hotkey} 快速启停")

    def _on_worker_triggered(self, count: int) -> None:
        self.trigger_count = count
        self.count_lbl.setText(str(count))

    def _on_worker_finished(self, reason: str) -> None:
        self._set_running_ui(False)
        self.status_hint_lbl.setText(reason)

    def _set_running_ui(self, running: bool) -> None:
        for w in (
            self.btn_select_detect,
            self.btn_select_click,
            self.btn_mode_motion,
            self.btn_mode_color,
            self.btn_mode_static,
            self.btn_eyedropper,
            self.slider_motion,
            self.step_tol,
            self.step_static_sec,
        ):
            w.setEnabled(not running)

        self.count_lbl.setObjectName("CountActive" if running else "CountIdle")
        self.count_lbl.style().unpolish(self.count_lbl)
        self.count_lbl.style().polish(self.count_lbl)

        if running:
            self.btn_start_stop.setObjectName("PrimaryStopBtn")
            self.btn_start_stop.setText(f"停止监控 ({self.config.hotkey})")
            self.tray_toggle_act.setText("停止监控")
            self.setWindowIcon(create_app_icon(active=True))
            self.tray_icon.setIcon(create_app_icon(active=True))
        else:
            self.btn_start_stop.setObjectName("PrimaryStartBtn")
            self.btn_start_stop.setText(f"开始监控 ({self.config.hotkey})")
            self.tray_toggle_act.setText("开始监控")
            self.setWindowIcon(create_app_icon(active=False))
            self.tray_icon.setIcon(create_app_icon(active=False))

        self.btn_start_stop.style().unpolish(self.btn_start_stop)
        self.btn_start_stop.style().polish(self.btn_start_stop)
