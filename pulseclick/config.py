"""Local JSON configuration persistence for PulseClick."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional


def get_default_config_path() -> Path:
    """Return the default user config path under %APPDATA%/PulseClick/config.json."""
    appdata = os.environ.get("APPDATA")
    if appdata:
        base = Path(appdata) / "PulseClick"
    else:
        base = Path.home() / ".pulseclick"
    return base / "config.json"


@dataclass
class AppConfig:
    """Persistent application configuration."""

    # Coordinates in physical screen pixels
    detect_area: Optional[list[int]] = None  # [x1, y1, x2, y2]
    click_pos: Optional[list[int]] = None    # [x, y]
    click_area: Optional[list[int]] = None   # [x1, y1, x2, y2] if selected as area

    # Detection mode: "motion" | "color" | "static"
    mode: str = "motion"

    # Mode 1: Motion (画面变化触发)
    motion_threshold: float = 15.0  # 1.0% ~ 80.0%

    # Mode 2: Color (指定颜色触发)
    color_rgb: list[int] = field(default_factory=lambda: [225, 45, 45])
    color_tolerance: int = 45       # 5 ~ 120
    color_ratio_threshold: float = 3.0  # 0.5% ~ 80.0%

    # Mode 3: Static (画面静止触发)
    static_duration: int = 15       # 5 ~ 300 seconds
    static_noise_tolerance: float = 0.5  # % diff considered static

    # Timing & safety
    scan_interval: float = 0.5      # seconds between frame checks
    pre_click_delay: float = 0.03   # seconds before mouse down after moving cursor
    cooldown: float = 3.0           # seconds after trigger
    trigger_mode: str = "loop"      # "loop" | "once" | "max"
    max_triggers: int = 10          # max triggers when trigger_mode == "max"
    hotkey: str = "F8"              # global start/stop hotkey
    restore_cursor: bool = True     # restore cursor after click
    auto_start: bool = False        # launch on Windows startup
    always_on_top: bool = False     # pin main window on top
    minimize_to_tray: bool = True

    def clamp(self) -> None:
        """Clamp numeric fields to valid ranges."""
        if self.mode not in ("motion", "color", "static"):
            self.mode = "motion"
        self.motion_threshold = max(1.0, min(80.0, float(self.motion_threshold)))
        if not isinstance(self.color_rgb, list) or len(self.color_rgb) != 3:
            self.color_rgb = [225, 45, 45]
        else:
            self.color_rgb = [max(0, min(255, int(c))) for c in self.color_rgb]
        self.color_tolerance = max(5, min(120, int(self.color_tolerance)))
        self.color_ratio_threshold = max(0.5, min(80.0, float(self.color_ratio_threshold)))
        self.static_duration = max(5, min(300, int(self.static_duration)))
        self.static_noise_tolerance = max(0.0, min(5.0, float(self.static_noise_tolerance)))
        self.scan_interval = max(0.1, min(5.0, float(self.scan_interval)))
        self.pre_click_delay = max(0.0, min(1.0, float(self.pre_click_delay)))
        self.cooldown = max(0.5, min(60.0, float(self.cooldown)))
        if self.trigger_mode not in ("loop", "once", "max"):
            self.trigger_mode = "loop"
        self.max_triggers = max(1, min(9999, int(self.max_triggers)))
        if not self.hotkey or not isinstance(self.hotkey, str):
            self.hotkey = "F8"
        self.restore_cursor = bool(self.restore_cursor)
        self.auto_start = bool(self.auto_start)
        self.always_on_top = bool(self.always_on_top)

    def save(self, path: Optional[Path] = None) -> None:
        """Save configuration to JSON file."""
        target = path or get_default_config_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        self.clamp()
        with open(target, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, ensure_ascii=False, indent=2)

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "AppConfig":
        """Load configuration from JSON file, falling back to defaults."""
        target = path or get_default_config_path()
        if not target.exists():
            return cls()
        try:
            with open(target, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return cls()
            valid_fields = {f_name for f_name in cls.__dataclass_fields__}
            filtered = {k: v for k, v in data.items() if k in valid_fields}
            cfg = cls(**filtered)
            cfg.clamp()
            return cfg
        except Exception:
            return cls()
