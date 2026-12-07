"""Automated tests for PulseClick core engine, DPI/Win32 helpers, hotkeys, and UI."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

# Ensure project root is importable
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pulseclick.config import AppConfig
from pulseclick.detector import DetectionEngine, TriggerGuard, capture_region_rgb
from pulseclick.main_window import HOTKEY_ID, MainWindow
from pulseclick.win32_input import (
    enable_dpi_awareness,
    get_cursor_pos,
    get_virtual_screen_rect,
    parse_hotkey,
    register_global_hotkey,
    unregister_global_hotkey,
)


class TestConfig(unittest.TestCase):
    def test_save_load_and_clamp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg = AppConfig(
                detect_area=[10, 20, 310, 220],
                click_pos=[500, 600],
                mode="color",
                motion_threshold=120.0,  # out of range -> clamp to 80.0
                color_rgb=[225, 45, 45],
                color_tolerance=2,       # out of range -> clamp to 5
                static_duration=500,     # out of range -> clamp to 300
                cooldown=0.1,            # out of range -> clamp to 0.5
                trigger_mode="loop",
                max_triggers=5,
                hotkey="F9",
            )
            cfg.save(cfg_path)
            loaded = AppConfig.load(cfg_path)
            self.assertEqual(loaded.detect_area, [10, 20, 310, 220])
            self.assertEqual(loaded.click_pos, [500, 600])
            self.assertEqual(loaded.mode, "color")
            self.assertEqual(loaded.motion_threshold, 80.0)
            self.assertEqual(loaded.color_tolerance, 5)
            self.assertEqual(loaded.static_duration, 300)
            self.assertEqual(loaded.cooldown, 0.5)
            self.assertEqual(loaded.trigger_mode, "loop")
            self.assertEqual(loaded.max_triggers, 5)
            self.assertEqual(loaded.hotkey, "F9")


class TestDetectionModes(unittest.TestCase):
    def test_motion_mode(self) -> None:
        cfg = AppConfig(mode="motion", motion_threshold=10.0)
        eng = DetectionEngine(cfg)
        base = np.zeros((100, 100, 3), dtype=np.uint8)

        # Frame 1 records baseline
        r1 = eng.evaluate(base)
        self.assertFalse(r1.triggered)

        # Identical frame -> 0% diff
        r2 = eng.evaluate(base.copy())
        self.assertFalse(r2.triggered)
        self.assertAlmostEqual(r2.metric_value, 0.0)

        # 25% of pixels changed -> > 10% threshold -> trigger
        changed = base.copy()
        changed[:50, :50, :] = 255
        r3 = eng.evaluate(changed)
        self.assertTrue(r3.triggered)
        self.assertGreaterEqual(r3.metric_value, 24.0)

    def test_color_mode(self) -> None:
        cfg = AppConfig(
            mode="color",
            color_rgb=[225, 45, 45],
            color_tolerance=45,
            color_ratio_threshold=5.0,
        )
        eng = DetectionEngine(cfg)

        # Blank frame -> 0%
        blank = np.zeros((100, 100, 3), dtype=np.uint8)
        r1 = eng.evaluate(blank)
        self.assertFalse(r1.triggered)

        # Pure red (255, 0, 0) in 10% of frame -> within tol 45 of (225, 45, 45)
        red_frame = blank.copy()
        red_frame[:10, :, :] = [255, 0, 0]
        r2 = eng.evaluate(red_frame)
        self.assertTrue(r2.triggered)
        self.assertAlmostEqual(r2.metric_value, 10.0)

        # Edge-triggered: stays red -> does not re-trigger until cleared
        r3 = eng.evaluate(red_frame)
        self.assertFalse(r3.triggered)

        # Cleared then re-appears -> triggers again
        eng.evaluate(blank)
        r4 = eng.evaluate(red_frame)
        self.assertTrue(r4.triggered)

    def test_static_mode(self) -> None:
        cfg = AppConfig(mode="static", static_duration=10, static_noise_tolerance=0.5)
        eng = DetectionEngine(cfg)
        frame_a = np.full((80, 80, 3), 120, dtype=np.uint8)
        frame_b = frame_a.copy()
        frame_b[:40, :40, :] = 200  # 25% change

        r1 = eng.evaluate(frame_a, now=100.0)
        self.assertFalse(r1.triggered)

        r2 = eng.evaluate(frame_a.copy(), now=105.0)
        self.assertFalse(r2.triggered)
        self.assertAlmostEqual(r2.static_elapsed, 5.0)

        # Motion resets static timer
        r3 = eng.evaluate(frame_b, now=108.0)
        self.assertFalse(r3.triggered)
        self.assertAlmostEqual(r3.static_elapsed, 0.0)

        # Static for 10s from t=108 -> triggers at t=118
        r4 = eng.evaluate(frame_b.copy(), now=118.0)
        self.assertTrue(r4.triggered)
        self.assertGreaterEqual(r4.static_elapsed, 10.0)

    def test_trigger_guard_once_and_loop(self) -> None:
        cfg_once = AppConfig(trigger_mode="once", cooldown=3.0)
        g1 = TriggerGuard(cfg_once)
        self.assertTrue(g1.can_trigger(now=10.0))
        self.assertTrue(g1.record_trigger(now=10.0))  # should stop
        self.assertFalse(g1.can_trigger(now=20.0))

        cfg_loop = AppConfig(trigger_mode="loop", cooldown=3.0)
        g_loop = TriggerGuard(cfg_loop)
        for i in range(5):
            self.assertFalse(g_loop.record_trigger(now=10.0 + i * 4.0))

        cfg_max = AppConfig(trigger_mode="max", max_triggers=2, cooldown=3.0)
        g2 = TriggerGuard(cfg_max)
        self.assertTrue(g2.can_trigger(now=10.0))
        self.assertFalse(g2.record_trigger(now=10.0))
        self.assertFalse(g2.can_trigger(now=11.5))  # in cooldown
        self.assertTrue(g2.can_trigger(now=13.1))   # cooldown passed
        self.assertTrue(g2.record_trigger(now=13.1))  # reached max=2 -> stop


class TestWin32DpiAndHotkey(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        enable_dpi_awareness()
        cls.app = QApplication.instance() or QApplication([])

    def test_dpi_screen_and_capture(self) -> None:
        left, top, width, height = get_virtual_screen_rect()
        self.assertGreater(width, 0)
        self.assertGreater(height, 0)
        cx, cy = get_cursor_pos()
        self.assertIsInstance(cx, int)
        self.assertIsInstance(cy, int)

        # Capture a 16x16 region on primary monitor (skip if running in locked/headless session)
        try:
            img = capture_region_rgb((0, 0, 16, 16))
            self.assertEqual(img.shape, (16, 16, 3))
        except Exception as exc:
            if "拒绝访问" in str(exc) or "ScreenShotError" in type(exc).__name__:
                self.skipTest(f"Desktop capture unavailable in non-interactive session: {exc}")
            raise

    def test_hotkey_parse_and_window_registration(self) -> None:
        self.assertIsNotNone(parse_hotkey("F8"))
        self.assertIsNotNone(parse_hotkey("Ctrl+Shift+S"))
        self.assertIsNone(parse_hotkey("InvalidKeyXYZ"))

        win = MainWindow()
        # Verify F8 (or configured hotkey) registered cleanly
        hwnd = int(win.winId())
        unregister_global_hotkey(hwnd, HOTKEY_ID)
        ok = register_global_hotkey(hwnd, HOTKEY_ID, "F8")
        self.assertTrue(ok)
        unregister_global_hotkey(hwnd, HOTKEY_ID)
        win._force_quit = True
        win.close()

    def test_compact_ui_modes_and_settings_window(self) -> None:
        win = MainWindow()
        win.show()
        QApplication.processEvents()

        # Verify 360x520 compact vertical layout
        self.assertEqual(win.width(), 360)
        self.assertEqual(win.height(), 520)

        # Verify 3-mode switching
        for idx in (0, 1, 2):
            win.mode_group.button(idx).click()
            QApplication.processEvents()
            self.assertEqual(win.mode_stack.currentIndex(), idx)

        # Verify SettingsWindow opens to the right (or left if near screen edge) without overlapping
        win.move(100, 100)
        win._on_open_settings()
        QApplication.processEvents()
        self.assertIsNotNone(win.settings_win)
        self.assertTrue(win.settings_win.isVisible())
        self.assertFalse(win.frameGeometry().intersects(win.settings_win.frameGeometry()))

        # Verify fixed SettingsWindow size and disabled max_row state across modes
        sw = win.settings_win
        fixed_sw_size = sw.size()
        sw.combo_trig.setCurrentIndex(0)  # 持续循环（不限次数）
        QApplication.processEvents()
        self.assertTrue(sw.max_row_widget.isVisible())
        self.assertFalse(sw.max_lbl.isEnabled())
        self.assertFalse(sw.step_max.isEnabled())
        self.assertEqual(sw.size(), fixed_sw_size)

        sw.combo_trig.setCurrentIndex(1)  # 仅触发 1 次
        QApplication.processEvents()
        self.assertTrue(sw.max_row_widget.isVisible())
        self.assertFalse(sw.max_lbl.isEnabled())
        self.assertFalse(sw.step_max.isEnabled())
        self.assertEqual(sw.size(), fixed_sw_size)

        sw.combo_trig.setCurrentIndex(2)  # 指定次数后停止
        QApplication.processEvents()
        self.assertTrue(sw.max_row_widget.isVisible())
        self.assertTrue(sw.max_lbl.isEnabled())
        self.assertTrue(sw.step_max.isEnabled())
        self.assertEqual(sw.size(), fixed_sw_size)

        # Verify pin toggle via SetWindowPos does NOT recreate HWND (zero flicker)
        orig_hwnd = int(win.winId())
        orig_pin = win.config.always_on_top
        win.btn_pin.click()
        QApplication.processEvents()
        self.assertEqual(win.config.always_on_top, not orig_pin)
        self.assertEqual(int(win.winId()), orig_hwnd)
        win.btn_pin.click()
        QApplication.processEvents()
        self.assertEqual(win.config.always_on_top, orig_pin)
        self.assertEqual(int(win.winId()), orig_hwnd)

        # Verify ModernStepper handles 3-digit values cleanly
        win.step_tol.setValue(120)
        self.assertEqual(win.step_tol.edit.text(), "120")
        win.step_static_sec.setValue(300)
        self.assertEqual(win.step_static_sec.edit.text(), "300")

        # Verify "了解更多" opens https://tools.bluen01.ccwu.cc
        with patch("pulseclick.settings_window.webbrowser.open") as mock_open:
            sw.btn_learn_more.click()
            mock_open.assert_called_once_with("https://tools.bluen01.ccwu.cc")

        win._force_quit = True
        win.close()

    def test_overlay_lifecycle_and_esc_restore(self) -> None:
        win = MainWindow()
        win.show()
        QApplication.processEvents()

        # 1. Select detect region -> overlay owned by win.overlay and visible
        win._on_select_detect_area()
        QApplication.processEvents()
        self.assertIsNotNone(win.overlay)
        self.assertGreater(len(win.overlay.panes), 0)
        pane = win.overlay.panes[0]
        self.assertTrue(pane.isVisible())

        # Wait >50ms so main window hides, then press Esc to cancel
        QTest.qWait(80)
        QTest.keyClick(pane, Qt.Key.Key_Escape)
        QApplication.processEvents()
        self.assertIsNone(win.overlay)
        self.assertTrue(win.isVisible())

        # 2. Select click target -> simulate Esc cancel
        win._on_select_click_target()
        QApplication.processEvents()
        self.assertIsNotNone(win.overlay)
        pane2 = win.overlay.panes[0]
        self.assertTrue(pane2.isVisible())
        QTest.qWait(80)
        QTest.keyClick(pane2, Qt.Key.Key_Escape)
        QApplication.processEvents()
        self.assertIsNone(win.overlay)
        self.assertTrue(win.isVisible())

        win._force_quit = True
        win.close()

    def test_compact_ui_modes_and_settings_window(self) -> None:
        win = MainWindow()
        win.show()
        QApplication.processEvents()

        # Verify 360x520 compact vertical layout
        self.assertEqual(win.width(), 360)
        self.assertEqual(win.height(), 520)

        # Verify 3-mode switching
        for idx in (0, 1, 2):
            win.mode_group.button(idx).click()
            QApplication.processEvents()
            self.assertEqual(win.mode_stack.currentIndex(), idx)

        # Verify SettingsWindow opens to the right (or left if near screen edge) without overlapping
        win.move(100, 100)
        win._on_open_settings()
        QApplication.processEvents()
        self.assertIsNotNone(win.settings_win)
        self.assertTrue(win.settings_win.isVisible())
        self.assertFalse(win.frameGeometry().intersects(win.settings_win.frameGeometry()))

        # Verify fixed SettingsWindow size and disabled max_row state across modes
        sw = win.settings_win
        fixed_sw_size = sw.size()
        sw.combo_trig.setCurrentIndex(0)  # 持续循环（不限次数）
        QApplication.processEvents()
        self.assertTrue(sw.max_row_widget.isVisible())
        self.assertFalse(sw.max_lbl.isEnabled())
        self.assertFalse(sw.step_max.isEnabled())
        self.assertEqual(sw.size(), fixed_sw_size)

        sw.combo_trig.setCurrentIndex(1)  # 仅触发 1 次
        QApplication.processEvents()
        self.assertTrue(sw.max_row_widget.isVisible())
        self.assertFalse(sw.max_lbl.isEnabled())
        self.assertFalse(sw.step_max.isEnabled())
        self.assertEqual(sw.size(), fixed_sw_size)

        sw.combo_trig.setCurrentIndex(2)  # 指定次数后停止
        QApplication.processEvents()
        self.assertTrue(sw.max_row_widget.isVisible())
        self.assertTrue(sw.max_lbl.isEnabled())
        self.assertTrue(sw.step_max.isEnabled())
        self.assertEqual(sw.size(), fixed_sw_size)

        # Verify pin toggle via SetWindowPos does NOT recreate HWND (zero flicker)
        orig_hwnd = int(win.winId())
        orig_pin = win.config.always_on_top
        win.btn_pin.click()
        QApplication.processEvents()
        self.assertEqual(win.config.always_on_top, not orig_pin)
        self.assertEqual(int(win.winId()), orig_hwnd)
        win.btn_pin.click()
        QApplication.processEvents()
        self.assertEqual(win.config.always_on_top, orig_pin)
        self.assertEqual(int(win.winId()), orig_hwnd)

        # Verify ModernStepper handles 3-digit values cleanly
        win.step_tol.setValue(120)
        self.assertEqual(win.step_tol.edit.text(), "120")
        win.step_static_sec.setValue(300)
        self.assertEqual(win.step_static_sec.edit.text(), "300")

        # Verify "了解更多" opens https://tools.bluen01.ccwu.cc
        with patch("pulseclick.settings_window.webbrowser.open") as mock_open:
            sw.btn_learn_more.click()
            mock_open.assert_called_once_with("https://tools.bluen01.ccwu.cc")

        win._force_quit = True
        win.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
