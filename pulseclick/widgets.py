"""Custom minimalist UI widgets for PulseClick (ModernStepper & ModernComboBox)."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPainter, QWheelEvent
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QWidget,
)

from .icons import render_svg_icon


class ModernStepper(QFrame):
    """Minimalist rounded [ - ] [ value ] [ + ] numeric stepper with wheel & direct edit."""

    valueChanged = Signal(float)

    def __init__(
        self,
        minimum: float = 0.0,
        maximum: float = 100.0,
        step: float = 1.0,
        decimals: int = 0,
        value: float = 0.0,
        suffix: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._min = float(minimum)
        self._max = float(maximum)
        self._step = float(step)
        self._decimals = int(decimals)
        self._value = float(value)

        self.setObjectName("ModernStepper")
        self.setFixedHeight(30)
        self.setStyleSheet(
            """
            QFrame#ModernStepper {
                background-color: #FFFFFF;
                border: 1px solid #E5E7EB;
                border-radius: 8px;
            }
            QFrame#ModernStepper:hover {
                border-color: #CBD5E1;
            }
            QFrame#ModernStepper:disabled {
                background-color: #F3F4F6;
                border-color: #E5E7EB;
            }
            QPushButton#StepBtn {
                background-color: transparent;
                border: none;
                border-radius: 6px;
                color: #475569;
                font-size: 14px;
                font-weight: 700;
                padding: 0px;
            }
            QPushButton#StepBtn:hover {
                background-color: #F1F5F9;
                color: #0F172A;
            }
            QPushButton#StepBtn:pressed {
                background-color: #E2E8F0;
            }
            QPushButton#StepBtn:disabled {
                color: #9CA3AF;
                background-color: transparent;
            }
            QLineEdit#StepEdit {
                border: none;
                background-color: transparent;
                color: #0F172A;
                font-family: "Consolas", "Microsoft YaHei UI", monospace;
                font-size: 12px;
                font-weight: 700;
                padding: 0px 2px;
            }
            QLineEdit#StepEdit:disabled {
                color: #9CA3AF;
            }
            QLabel#StepSuffix {
                color: #64748B;
                font-size: 11px;
                padding-right: 4px;
            }
            QLabel#StepSuffix:disabled {
                color: #9CA3AF;
            }
            """
        )

        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(0)

        self.btn_minus = QPushButton("-")
        self.btn_minus.setObjectName("StepBtn")
        self.btn_minus.setFixedSize(26, 24)
        self.btn_minus.clicked.connect(lambda: self.step_by(-self._step))

        self.edit = QLineEdit()
        self.edit.setObjectName("StepEdit")
        self.edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.edit.setMinimumWidth(38)
        self.edit.editingFinished.connect(self._on_edit_finished)

        self.btn_plus = QPushButton("+")
        self.btn_plus.setObjectName("StepBtn")
        self.btn_plus.setFixedSize(26, 24)
        self.btn_plus.clicked.connect(lambda: self.step_by(self._step))

        lay.addWidget(self.btn_minus)
        lay.addWidget(self.edit, 1)
        if suffix:
            lbl = QLabel(suffix)
            lbl.setObjectName("StepSuffix")
            lay.addWidget(lbl)
        lay.addWidget(self.btn_plus)

        self.setValue(self._value, emit=False)

    def value(self) -> float:
        return self._value

    def intValue(self) -> int:
        return int(round(self._value))

    def setValue(self, val: float, emit: bool = True) -> None:
        clamped = max(self._min, min(self._max, float(val)))
        if self._decimals == 0:
            clamped = float(round(clamped))
        else:
            clamped = round(clamped, self._decimals)
        changed = abs(clamped - self._value) > 1e-9
        self._value = clamped
        self._refresh_text()
        if emit and changed:
            self.valueChanged.emit(self._value)

    def step_by(self, delta: float) -> None:
        self.setValue(self._value + delta, emit=True)

    def _refresh_text(self) -> None:
        if self._decimals == 0:
            self.edit.setText(str(int(round(self._value))))
        else:
            self.edit.setText(f"{self._value:.{self._decimals}f}")

    def _on_edit_finished(self) -> None:
        txt = self.edit.text().strip()
        try:
            parsed = float(txt)
            self.setValue(parsed, emit=True)
        except ValueError:
            self._refresh_text()

    def wheelEvent(self, event: QWheelEvent) -> None:
        if not self.isEnabled():
            return
        delta = event.angleDelta().y()
        if delta > 0:
            self.step_by(self._step)
        elif delta < 0:
            self.step_by(-self._step)
        event.accept()


class ModernComboBox(QComboBox):
    """Minimalist pure-white rounded QComboBox with a crisp monochrome SVG chevron."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(30)
        self._chevron = render_svg_icon("chevron_down", "#64748B", 13)
        self.setStyleSheet(
            """
            QComboBox {
                background-color: #FFFFFF;
                border: 1px solid #E5E7EB;
                border-radius: 8px;
                padding: 4px 26px 4px 10px;
                color: #0F172A;
                font-size: 12px;
                font-weight: 500;
            }
            QComboBox:hover, QComboBox:focus {
                border-color: #10B981;
            }
            QComboBox::drop-down {
                border: none;
                width: 24px;
                background: transparent;
            }
            QComboBox::down-arrow {
                image: none;
                width: 0px;
                height: 0px;
            }
            QComboBox QAbstractItemView {
                background-color: #FFFFFF;
                border: 1px solid #E5E7EB;
                border-radius: 8px;
                padding: 4px;
                outline: 0px;
                selection-background-color: #ECFDF5;
                selection-color: #047857;
            }
            QComboBox QAbstractItemView::item {
                min-height: 26px;
                padding: 2px 8px;
                border-radius: 5px;
            }
            """
        )

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        pix = self._chevron.pixmap(13, 13)
        x = self.width() - 20
        y = (self.height() - 13) // 2
        painter.drawPixmap(x, y, pix)
        painter.end()
