"""Screen capture and three-mode detection engine for PulseClick."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional, Tuple

import mss
import numpy as np

from .config import AppConfig


def capture_region_rgb(bbox: Tuple[int, int, int, int]) -> np.ndarray:
    """Capture a physical-pixel region (x1, y1, x2, y2) and return an (H, W, 3) uint8 RGB array."""
    x1, y1, x2, y2 = bbox
    width = max(1, int(x2) - int(x1))
    height = max(1, int(y2) - int(y1))
    monitor = {
        "left": int(x1),
        "top": int(y1),
        "width": width,
        "height": height,
    }
    with mss.MSS() as sct:
        shot = sct.grab(monitor)
        # mss returns BGRA; convert to RGB uint8
        arr = np.asarray(shot, dtype=np.uint8)
        return arr[:, :, [2, 1, 0]].copy()


def sample_pixel_rgb(x: int, y: int) -> Tuple[int, int, int]:
    """Sample a single physical pixel (x, y) and return (R, G, B)."""
    arr = capture_region_rgb((x, y, x + 1, y + 1))
    r, g, b = arr[0, 0]
    return int(r), int(g), int(b)


@dataclass
class EvaluationResult:
    """Result of evaluating a single frame."""

    triggered: bool
    metric_value: float  # diff% for motion/static, match% for color
    metric_label: str    # human-readable metric summary
    static_elapsed: float = 0.0


class DetectionEngine:
    """Evaluates RGB frames according to the configured detection mode."""

    PIXEL_CHANGE_THRESHOLD = 18

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.baseline_frame: Optional[np.ndarray] = None
        self.prev_frame: Optional[np.ndarray] = None
        self.static_since: Optional[float] = None
        self._color_active: bool = False  # edge-trigger guard for color mode

    def reset(self) -> None:
        """Reset all internal frame history and timers."""
        self.baseline_frame = None
        self.prev_frame = None
        self.static_since = None
        self._color_active = False

    def reset_after_trigger(self) -> None:
        """Reset per-cycle state after a trigger in loop mode."""
        self.baseline_frame = None
        self.static_since = None
        self._color_active = True

    @staticmethod
    def _downsample(frame: np.ndarray, max_dim: int = 320) -> np.ndarray:
        """Downsample large frames with striding for fast, low-CPU evaluation."""
        h, w = frame.shape[:2]
        step = max(1, max(h, w) // max_dim)
        if step > 1:
            return frame[::step, ::step, :]
        return frame

    def evaluate(self, frame_rgb: np.ndarray, now: Optional[float] = None) -> EvaluationResult:
        """Evaluate an (H, W, 3) uint8 RGB frame and return EvaluationResult."""
        ts = time.monotonic() if now is None else float(now)
        small = self._downsample(frame_rgb)
        mode = self.config.mode

        if mode == "motion":
            return self._eval_motion(small)
        if mode == "color":
            return self._eval_color(small)
        if mode == "static":
            return self._eval_static(small, ts)
        return self._eval_motion(small)

    def _eval_motion(self, frame: np.ndarray) -> EvaluationResult:
        if self.baseline_frame is None or self.baseline_frame.shape != frame.shape:
            self.baseline_frame = frame.copy()
            return EvaluationResult(
                triggered=False,
                metric_value=0.0,
                metric_label="基准帧已记录 (差异 0.0%)",
            )

        diff = np.abs(frame.astype(np.int16) - self.baseline_frame.astype(np.int16))
        max_diff = np.max(diff, axis=2)
        changed = np.count_nonzero(max_diff > self.PIXEL_CHANGE_THRESHOLD)
        total = max(1, max_diff.size)
        diff_pct = (changed / total) * 100.0
        triggered = diff_pct >= self.config.motion_threshold
        return EvaluationResult(
            triggered=triggered,
            metric_value=diff_pct,
            metric_label=f"画面差异 {diff_pct:.1f}% / 阈值 {self.config.motion_threshold:.1f}%",
        )

    def _eval_color(self, frame: np.ndarray) -> EvaluationResult:
        target = np.array(self.config.color_rgb, dtype=np.int16).reshape(1, 1, 3)
        tol = int(self.config.color_tolerance)
        diff = np.abs(frame.astype(np.int16) - target)
        matched = np.count_nonzero(np.max(diff, axis=2) <= tol)
        total = max(1, frame.shape[0] * frame.shape[1])
        match_pct = (matched / total) * 100.0

        above = match_pct >= self.config.color_ratio_threshold
        if above and not self._color_active:
            self._color_active = True
            triggered = True
        else:
            if not above:
                self._color_active = False
            triggered = False

        return EvaluationResult(
            triggered=triggered,
            metric_value=match_pct,
            metric_label=f"目标色占比 {match_pct:.1f}% / 阈值 {self.config.color_ratio_threshold:.1f}%",
        )

    def _eval_static(self, frame: np.ndarray, now: float) -> EvaluationResult:
        if self.prev_frame is None or self.prev_frame.shape != frame.shape:
            self.prev_frame = frame.copy()
            self.static_since = now
            return EvaluationResult(
                triggered=False,
                metric_value=0.0,
                metric_label=f"静止计时 0.0s / {self.config.static_duration}s",
                static_elapsed=0.0,
            )

        diff = np.abs(frame.astype(np.int16) - self.prev_frame.astype(np.int16))
        max_diff = np.max(diff, axis=2)
        changed = np.count_nonzero(max_diff > self.PIXEL_CHANGE_THRESHOLD)
        total = max(1, max_diff.size)
        diff_pct = (changed / total) * 100.0
        self.prev_frame = frame.copy()

        if diff_pct <= self.config.static_noise_tolerance:
            if self.static_since is None:
                self.static_since = now
            elapsed = max(0.0, now - self.static_since)
        else:
            self.static_since = now
            elapsed = 0.0

        triggered = elapsed >= float(self.config.static_duration)
        return EvaluationResult(
            triggered=triggered,
            metric_value=diff_pct,
            metric_label=f"静止计时 {elapsed:.1f}s / {self.config.static_duration}s (差异 {diff_pct:.1f}%)",
            static_elapsed=elapsed,
        )


class TriggerGuard:
    """Enforces cooldown, single-trigger vs loop-trigger, and max trigger limits."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.trigger_count: int = 0
        self.last_trigger_time: Optional[float] = None

    def reset(self) -> None:
        self.trigger_count = 0
        self.last_trigger_time = None

    def can_trigger(self, now: Optional[float] = None) -> bool:
        ts = time.monotonic() if now is None else float(now)
        if self.config.trigger_mode == "once" and self.trigger_count >= 1:
            return False
        if (
            self.config.trigger_mode == "max"
            and self.config.max_triggers > 0
            and self.trigger_count >= self.config.max_triggers
        ):
            return False
        if self.last_trigger_time is not None:
            if (ts - self.last_trigger_time) < self.config.cooldown:
                return False
        return True

    def record_trigger(self, now: Optional[float] = None) -> bool:
        """Record a trigger and return True if monitoring should stop afterward."""
        ts = time.monotonic() if now is None else float(now)
        self.trigger_count += 1
        self.last_trigger_time = ts
        if self.config.trigger_mode == "once":
            return True
        if (
            self.config.trigger_mode == "max"
            and self.config.max_triggers > 0
            and self.trigger_count >= self.config.max_triggers
        ):
            return True
        return False
