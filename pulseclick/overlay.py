"""High-DPI, multi-monitor fullscreen overlays for region selection, click targeting, and eyedropper."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

from PySide6.QtCore import QObject, QPoint, QRect, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QGuiApplication,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import QWidget

from .detector import sample_pixel_rgb
from .win32_input import get_cursor_pos


@dataclass
class OverlayResult:
    """Result returned by fullscreen selection overlays."""

    cancelled: bool = True
    region: Optional[Tuple[int, int, int, int]] = None  # physical (x1, y1, x2, y2)
    point: Optional[Tuple[int, int]] = None             # physical (x, y)
    color_rgb: Optional[Tuple[int, int, int]] = None    # (r, g, b)


class _ScreenOverlayPane(QWidget):
    """Independent top-level translucent overlay pane for a single screen."""

    def __init__(self, screen, controller: "ScreenOverlay") -> None:
        super().__init__(None)
        self.screen_obj = screen
        self.controller = controller
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setGeometry(screen.geometry())

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.setGeometry(self.screen_obj.geometry())

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.controller.cancel()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.controller.cancel()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self.controller.on_press(QCursor.pos(), get_cursor_pos())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self.controller.on_move(QCursor.pos(), get_cursor_pos())

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.controller.on_release(QCursor.pos(), get_cursor_pos())

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        ctrl = self.controller
        geo = self.geometry()
        mask_color = QColor(15, 23, 42, 95)  # ~37% dark mask to guarantee mouse capture

        has_sel = (
            ctrl.mode in ("region", "click")
            and ctrl.dragging
            and ctrl.start_qt is not None
            and ctrl.curr_qt is not None
        )

        if has_sel:
            p1 = ctrl.start_qt - geo.topLeft()
            p2 = ctrl.curr_qt - geo.topLeft()
            sel_rect = QRect(p1, p2).normalized().intersected(self.rect())
        else:
            sel_rect = QRect()

        if has_sel and not sel_rect.isEmpty():
            # Draw dimmed mask around the cutout selection
            w, h = self.width(), self.height()
            painter.fillRect(QRect(0, 0, w, sel_rect.top()), mask_color)
            painter.fillRect(QRect(0, sel_rect.bottom() + 1, w, h - sel_rect.bottom() - 1), mask_color)
            painter.fillRect(QRect(0, sel_rect.top(), sel_rect.left(), sel_rect.height()), mask_color)
            painter.fillRect(
                QRect(sel_rect.right() + 1, sel_rect.top(), w - sel_rect.right() - 1, sel_rect.height()),
                mask_color,
            )
            # Highlighted cutout interior
            painter.fillRect(sel_rect, QColor(16, 185, 129, 28))
            painter.setPen(QPen(QColor("#10B981"), 2, Qt.PenStyle.SolidLine))
            painter.drawRect(sel_rect)

            if ctrl.start_phys and ctrl.curr_phys:
                pw = abs(ctrl.curr_phys[0] - ctrl.start_phys[0])
                ph = abs(ctrl.curr_phys[1] - ctrl.start_phys[1])
                label = f"{pw} × {ph} px · 松开确认 · Esc/右键取消"
                if ctrl.mode == "click":
                    cx = (ctrl.start_phys[0] + ctrl.curr_phys[0]) // 2
                    cy = (ctrl.start_phys[1] + ctrl.curr_phys[1]) // 2
                    label = f"中心点 ({cx}, {cy})  |  {pw} × {ph} px"
                    center_local = sel_rect.center()
                    painter.setPen(QPen(QColor("#10B981"), 2))
                    painter.drawLine(center_local.x() - 10, center_local.y(), center_local.x() + 10, center_local.y())
                    painter.drawLine(center_local.x(), center_local.y() - 10, center_local.x(), center_local.y() + 10)
                self._draw_badge(painter, sel_rect.topLeft() + QPoint(0, -28), label)
        else:
            painter.fillRect(self.rect(), mask_color)

        # Top instruction pill
        if self.screen_obj == QGuiApplication.primaryScreen() or len(ctrl.panes) == 1:
            self._draw_banner(painter, ctrl.banner_text)

        if ctrl.mode == "click" and not ctrl.dragging and ctrl.curr_qt and ctrl.curr_phys:
            local_pt = ctrl.curr_qt - geo.topLeft()
            if self.rect().contains(local_pt):
                painter.setPen(QPen(QColor("#10B981"), 1.5))
                painter.drawLine(local_pt.x() - 14, local_pt.y(), local_pt.x() + 14, local_pt.y())
                painter.drawLine(local_pt.x(), local_pt.y() - 14, local_pt.x(), local_pt.y() + 14)
                painter.drawEllipse(local_pt, 6, 6)
                self._draw_badge(
                    painter,
                    local_pt + QPoint(16, 16),
                    f"X: {ctrl.curr_phys[0]}, Y: {ctrl.curr_phys[1]}",
                )

        elif ctrl.mode == "color" and ctrl.curr_qt and ctrl.curr_phys:
            local_pt = ctrl.curr_qt - geo.topLeft()
            if self.rect().contains(local_pt) and ctrl.hovered_rgb is not None:
                r, g, b = ctrl.hovered_rgb
                hex_str = f"#{r:02X}{g:02X}{b:02X}"
                self._draw_color_badge(painter, local_pt + QPoint(18, 18), (r, g, b), hex_str)

        painter.end()

    def _draw_banner(self, painter: QPainter, text: str) -> None:
        font = QFont("Microsoft YaHei UI", 10, QFont.Weight.DemiBold)
        painter.setFont(font)
        fm = painter.fontMetrics()
        tw = fm.horizontalAdvance(text) + 36
        th = 36
        x = (self.width() - tw) // 2
        y = 24
        pill = QRect(x, y, tw, th)
        painter.setPen(QPen(QColor("#E2E8F0"), 1))
        painter.setBrush(QColor(255, 255, 255, 242))
        painter.drawRoundedRect(pill, 18, 18)
        painter.setPen(QColor("#0F172A"))
        painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_badge(self, painter: QPainter, pos: QPoint, text: str) -> None:
        font = QFont("Microsoft YaHei UI", 9, QFont.Weight.Bold)
        painter.setFont(font)
        fm = painter.fontMetrics()
        tw = fm.horizontalAdvance(text) + 18
        th = 24
        x = max(8, min(self.width() - tw - 8, pos.x()))
        y = max(8, min(self.height() - th - 8, pos.y()))
        rect = QRect(x, y, tw, th)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(15, 23, 42, 225))
        painter.drawRoundedRect(rect, 6, 6)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_color_badge(
        self, painter: QPainter, pos: QPoint, rgb: Tuple[int, int, int], hex_str: str
    ) -> None:
        text = f"{hex_str}  ({rgb[0]}, {rgb[1]}, {rgb[2]})"
        font = QFont("Consolas", 9, QFont.Weight.Bold)
        painter.setFont(font)
        fm = painter.fontMetrics()
        tw = fm.horizontalAdvance(text) + 40
        th = 28
        x = max(8, min(self.width() - tw - 8, pos.x()))
        y = max(8, min(self.height() - th - 8, pos.y()))
        rect = QRect(x, y, tw, th)
        painter.setPen(QPen(QColor("#CBD5E1"), 1))
        painter.setBrush(QColor(255, 255, 255, 245))
        painter.drawRoundedRect(rect, 8, 8)
        swatch = QRect(x + 8, y + 6, 16, 16)
        painter.setPen(QPen(QColor("#94A3B8"), 1))
        painter.setBrush(QColor(*rgb))
        painter.drawRoundedRect(swatch, 4, 4)
        painter.setPen(QColor("#0F172A"))
        painter.drawText(QRect(x + 30, y, tw - 34, th), Qt.AlignmentFlag.AlignVCenter, text)


class ScreenOverlay(QObject):
    """Owns and coordinates one _ScreenOverlayPane per monitor without nested event loops."""

    finished = Signal(object)  # emits OverlayResult

    def __init__(self, mode: str, banner_text: str, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.mode = mode
        self.banner_text = banner_text
        self.panes: List[_ScreenOverlayPane] = []
        self._closed = False

        self.dragging = False
        self.start_qt: Optional[QPoint] = None
        self.curr_qt: Optional[QPoint] = None
        self.start_phys: Optional[Tuple[int, int]] = None
        self.curr_phys: Optional[Tuple[int, int]] = None
        self.hovered_rgb: Optional[Tuple[int, int, int]] = None

    def start(self) -> None:
        """Create, show, and focus overlay panes across all screens."""
        try:
            screens = QGuiApplication.screens()
            if not screens:
                self._finish(OverlayResult(cancelled=True))
                return
            for scr in screens:
                pane = _ScreenOverlayPane(scr, self)
                self.panes.append(pane)
                pane.show()
                pane.raise_()
            # Activate the pane containing the cursor (or primary pane)
            cur_qt = QCursor.pos()
            target_pane = next(
                (p for p in self.panes if p.geometry().contains(cur_qt)),
                self.panes[0],
            )
            target_pane.activateWindow()
            target_pane.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
        except Exception:
            self._finish(OverlayResult(cancelled=True))

    def _repaint_all(self) -> None:
        for p in self.panes:
            p.update()

    def close_all(self) -> None:
        """Close and destroy all overlay panes."""
        for p in self.panes:
            try:
                p.close()
                p.deleteLater()
            except Exception:
                pass
        self.panes.clear()

    def _finish(self, result: OverlayResult) -> None:
        if self._closed:
            return
        self._closed = True
        self.close_all()
        self.finished.emit(result)

    def cancel(self) -> None:
        self._finish(OverlayResult(cancelled=True))

    def on_press(self, qt_pos: QPoint, phys_pos: Tuple[int, int]) -> None:
        if self.mode == "color":
            for p in self.panes:
                p.hide()
            QGuiApplication.processEvents()
            try:
                rgb = sample_pixel_rgb(phys_pos[0], phys_pos[1])
                self._finish(OverlayResult(cancelled=False, point=phys_pos, color_rgb=rgb))
            except Exception:
                self._finish(OverlayResult(cancelled=True))
            return

        self.dragging = True
        self.start_qt = qt_pos
        self.curr_qt = qt_pos
        self.start_phys = phys_pos
        self.curr_phys = phys_pos
        self._repaint_all()

    def on_move(self, qt_pos: QPoint, phys_pos: Tuple[int, int]) -> None:
        self.curr_qt = qt_pos
        self.curr_phys = phys_pos
        if self.mode == "color":
            try:
                self.hovered_rgb = sample_pixel_rgb(phys_pos[0], phys_pos[1])
            except Exception:
                pass
        self._repaint_all()

    def on_release(self, qt_pos: QPoint, phys_pos: Tuple[int, int]) -> None:
        if not self.dragging or self.start_phys is None:
            return
        self.dragging = False
        x1 = min(self.start_phys[0], phys_pos[0])
        y1 = min(self.start_phys[1], phys_pos[1])
        x2 = max(self.start_phys[0], phys_pos[0])
        y2 = max(self.start_phys[1], phys_pos[1])

        if self.mode == "region":
            if (x2 - x1) < 5 or (y2 - y1) < 5:
                self._repaint_all()
                return
            self._finish(OverlayResult(cancelled=False, region=(x1, y1, x2, y2)))
        elif self.mode == "click":
            if (x2 - x1) < 6 and (y2 - y1) < 6:
                self._finish(OverlayResult(cancelled=False, point=phys_pos, region=None))
            else:
                cx = (x1 + x2) // 2
                cy = (y1 + y2) // 2
                self._finish(
                    OverlayResult(cancelled=False, point=(cx, cy), region=(x1, y1, x2, y2))
                )
