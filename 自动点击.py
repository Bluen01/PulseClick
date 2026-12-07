import tkinter as tk
from tkinter import messagebox
from PIL import ImageGrab
import ctypes
import ctypes.wintypes
import threading
import time


# =========================================================
# Windows DPI
# =========================================================

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


user32 = ctypes.windll.user32

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004


# =========================================================
# 获取鼠标位置
# =========================================================

def get_mouse_position():

    point = ctypes.wintypes.POINT()

    user32.GetCursorPos(
        ctypes.byref(point)
    )

    return point.x, point.y


# =========================================================
# 模拟点击
# =========================================================

def mouse_click(x, y):

    old_x, old_y = get_mouse_position()

    try:

        # 移动到目标
        user32.SetCursorPos(
            int(x),
            int(y)
        )

        time.sleep(0.08)

        # 按下
        user32.mouse_event(
            MOUSEEVENTF_LEFTDOWN,
            0,
            0,
            0,
            0
        )

        time.sleep(0.08)

        # 松开
        user32.mouse_event(
            MOUSEEVENTF_LEFTUP,
            0,
            0,
            0,
            0
        )

        time.sleep(0.08)

    finally:

        # 恢复鼠标位置
        user32.SetCursorPos(
            int(old_x),
            int(old_y)
        )


# =========================================================
# 屏幕尺寸
# =========================================================

def get_screen_size():

    width = user32.GetSystemMetrics(0)
    height = user32.GetSystemMetrics(1)

    return width, height


# =========================================================
# 主程序
# =========================================================

class ColorAutoClicker:

    def __init__(self, root):

        self.root = root

        self.root.title(
            "红色检测自动点击工具 - 诊断版"
        )

        self.root.geometry(
            "560x560"
        )

        self.root.resizable(
            False,
            False
        )

        self.detect_area = None
        self.click_area = None

        self.running = False
        self.red_triggered = False

        self.interval = 1.0

        self.create_ui()

    # =====================================================
    # UI
    # =====================================================

    def create_ui(self):

        tk.Label(
            self.root,
            text="红色检测自动点击工具",
            font=("Microsoft YaHei", 18, "bold")
        ).pack(
            pady=(20, 15)
        )

        # -------------------------------------------------
        # 屏幕信息
        # -------------------------------------------------

        width, height = get_screen_size()

        self.screen_info = tk.Label(
            self.root,
            text=f"系统屏幕尺寸：{width} × {height}",
            font=("Microsoft YaHei", 10),
            fg="gray"
        )

        self.screen_info.pack(
            pady=(0, 10)
        )

        # -------------------------------------------------
        # 检测区域
        # -------------------------------------------------

        frame = tk.Frame(self.root)

        frame.pack(
            fill="x",
            padx=30,
            pady=5
        )

        tk.Label(
            frame,
            text="检测区域：",
            font=("Microsoft YaHei", 11)
        ).pack(side="left")

        self.detect_label = tk.Label(
            frame,
            text="未设置",
            width=30,
            anchor="w"
        )

        self.detect_label.pack(
            side="left"
        )

        tk.Button(
            frame,
            text="框选",
            width=8,
            command=self.select_detect_area
        ).pack(
            side="right"
        )

        # -------------------------------------------------
        # 点击区域
        # -------------------------------------------------

        frame = tk.Frame(self.root)

        frame.pack(
            fill="x",
            padx=30,
            pady=5
        )

        tk.Label(
            frame,
            text="点击区域：",
            font=("Microsoft YaHei", 11)
        ).pack(side="left")

        self.click_label = tk.Label(
            frame,
            text="未设置",
            width=30,
            anchor="w"
        )

        self.click_label.pack(
            side="left"
        )

        tk.Button(
            frame,
            text="框选",
            width=8,
            command=self.select_click_area
        ).pack(
            side="right"
        )

        # -------------------------------------------------
        # 红色阈值
        # -------------------------------------------------

        frame = tk.Frame(self.root)

        frame.pack(
            fill="x",
            padx=30,
            pady=(15, 5)
        )

        tk.Label(
            frame,
            text="红色阈值：",
            font=("Microsoft YaHei", 11)
        ).pack(side="left")

        self.threshold = tk.IntVar(
            value=5
        )

        tk.Scale(
            frame,
            from_=1,
            to=300,
            orient="horizontal",
            variable=self.threshold,
            length=280
        ).pack(
            side="left"
        )

        # -------------------------------------------------
        # 状态
        # -------------------------------------------------

        frame = tk.Frame(self.root)

        frame.pack(
            fill="x",
            padx=30,
            pady=(15, 5)
        )

        tk.Label(
            frame,
            text="状态：",
            font=("Microsoft YaHei", 11)
        ).pack(
            side="left"
        )

        self.status = tk.StringVar(
            value="等待设置区域"
        )

        tk.Label(
            frame,
            textvariable=self.status,
            font=("Microsoft YaHei", 11),
            fg="green"
        ).pack(
            side="left"
        )

        # -------------------------------------------------
        # 红色像素
        # -------------------------------------------------

        frame = tk.Frame(self.root)

        frame.pack(
            fill="x",
            padx=30,
            pady=5
        )

        tk.Label(
            frame,
            text="红色像素：",
            font=("Microsoft YaHei", 11)
        ).pack(
            side="left"
        )

        self.pixel_text = tk.StringVar(
            value="0"
        )

        tk.Label(
            frame,
            textvariable=self.pixel_text,
            font=("Microsoft YaHei", 11, "bold")
        ).pack(
            side="left"
        )

        # -------------------------------------------------
        # 鼠标位置
        # -------------------------------------------------

        frame = tk.Frame(self.root)

        frame.pack(
            fill="x",
            padx=30,
            pady=5
        )

        tk.Label(
            frame,
            text="当前鼠标：",
            font=("Microsoft YaHei", 11)
        ).pack(
            side="left"
        )

        self.mouse_text = tk.StringVar(
            value="0, 0"
        )

        tk.Label(
            frame,
            textvariable=self.mouse_text,
            font=("Microsoft YaHei", 11)
        ).pack(
            side="left"
        )

        # -------------------------------------------------
        # 检测结果
        # -------------------------------------------------

        frame = tk.Frame(self.root)

        frame.pack(
            fill="x",
            padx=30,
            pady=5
        )

        tk.Label(
            frame,
            text="检测结果：",
            font=("Microsoft YaHei", 11)
        ).pack(
            side="left"
        )

        self.result_text = tk.StringVar(
            value="尚未检测"
        )

        tk.Label(
            frame,
            textvariable=self.result_text,
            font=("Microsoft YaHei", 10)
        ).pack(
            side="left"
        )

        # -------------------------------------------------
        # 按钮
        # -------------------------------------------------

        frame = tk.Frame(self.root)

        frame.pack(
            pady=20
        )

        self.start_button = tk.Button(
            frame,
            text="开始检测",
            width=14,
            height=2,
            command=self.start
        )

        self.start_button.pack(
            side="left",
            padx=5
        )

        self.stop_button = tk.Button(
            frame,
            text="停止",
            width=14,
            height=2,
            command=self.stop,
            state="disabled"
        )

        self.stop_button.pack(
            side="left",
            padx=5
        )

        # -------------------------------------------------
        # 测试
        # -------------------------------------------------

        frame = tk.Frame(self.root)

        frame.pack(
            pady=5
        )

        tk.Button(
            frame,
            text="立即检测一次",
            width=18,
            command=self.test_detection
        ).pack(
            side="left",
            padx=5
        )

        tk.Button(
            frame,
            text="测试点击",
            width=18,
            command=self.test_click
        ).pack(
            side="left",
            padx=5
        )

        # -------------------------------------------------
        # 鼠标位置持续显示
        # -------------------------------------------------

        self.update_mouse_position()

    # =====================================================
    # 鼠标位置
    # =====================================================

    def update_mouse_position(self):

        try:

            x, y = get_mouse_position()

            self.mouse_text.set(
                f"{x}, {y}"
            )

        except Exception:
            pass

        self.root.after(
            200,
            self.update_mouse_position
        )

    # =====================================================
    # 检测区域
    # =====================================================

    def select_detect_area(self):

        self.root.withdraw()

        time.sleep(0.3)

        selector = AreaSelector(
            self.root,
            "请选择【检测区域】"
        )

        self.root.deiconify()

        if selector.result:

            self.detect_area = selector.result

            self.detect_label.config(
                text=str(
                    self.detect_area
                )
            )

            self.status.set(
                "检测区域已设置"
            )

    # =====================================================
    # 点击区域
    # =====================================================

    def select_click_area(self):

        self.root.withdraw()

        time.sleep(0.3)

        selector = AreaSelector(
            self.root,
            "请选择【点击区域】"
        )

        self.root.deiconify()

        if selector.result:

            self.click_area = selector.result

            self.click_label.config(
                text=str(
                    self.click_area
                )
            )

            self.status.set(
                "点击区域已设置"
            )

    # =====================================================
    # 红色检测
    # =====================================================

    def detect_red(self):

        x1, y1, x2, y2 = self.detect_area

        screenshot = ImageGrab.grab(
            bbox=(
                x1,
                y1,
                x2,
                y2
            ),
            all_screens=True
        )

        image = screenshot.convert(
            "RGB"
        )

        width, height = image.size

        red_count = 0

        for y in range(
            0,
            height,
            2
        ):

            for x in range(
                0,
                width,
                2
            ):

                r, g, b = image.getpixel(
                    (x, y)
                )

                if (
                    r >= 140
                    and r > g * 1.30
                    and r > b * 1.30
                    and r - g >= 40
                    and r - b >= 40
                ):

                    red_count += 1

        return red_count, (
            width,
            height
        )

    # =====================================================
    # 立即检测
    # =====================================================

    def test_detection(self):

        if not self.detect_area:

            messagebox.showwarning(
                "提示",
                "请先框选检测区域！"
            )

            return

        try:

            count, size = self.detect_red()

            self.pixel_text.set(
                str(count)
            )

            self.result_text.set(
                f"截图尺寸：{size[0]} × {size[1]}"
            )

            if count >= self.threshold.get():

                self.status.set(
                    "检测到红色"
                )

            else:

                self.status.set(
                    "没有检测到红色"
                )

        except Exception as e:

            messagebox.showerror(
                "错误",
                str(e)
            )

    # =====================================================
    # 测试点击
    # =====================================================

    def test_click(self):

        if not self.click_area:

            messagebox.showwarning(
                "提示",
                "请先框选点击区域！"
            )

            return

        x1, y1, x2, y2 = self.click_area

        x = (x1 + x2) // 2
        y = (y1 + y2) // 2

        self.result_text.set(
            f"测试点击：{x}, {y}"
        )

        mouse_click(
            x,
            y
        )

        self.status.set(
            "测试点击完成"
        )

    # =====================================================
    # 开始
    # =====================================================

    def start(self):

        if not self.detect_area:

            messagebox.showwarning(
                "提示",
                "请先框选检测区域！"
            )

            return

        if not self.click_area:

            messagebox.showwarning(
                "提示",
                "请先框选点击区域！"
            )

            return

        self.running = True
        self.red_triggered = False

        self.start_button.config(
            state="disabled"
        )

        self.stop_button.config(
            state="normal"
        )

        self.status.set(
            "正在检测..."
        )

        threading.Thread(
            target=self.detect_loop,
            daemon=True
        ).start()

    # =====================================================
    # 停止
    # =====================================================

    def stop(self):

        self.running = False
        self.red_triggered = False

        self.start_button.config(
            state="normal"
        )

        self.stop_button.config(
            state="disabled"
        )

        self.status.set(
            "已停止"
        )

    # =====================================================
    # 自动检测
    # =====================================================

    def detect_loop(self):

        while self.running:

            try:

                count, size = self.detect_red()

                self.root.after(
                    0,
                    lambda c=count:
                    self.pixel_text.set(
                        str(c)
                    )
                )

                if count >= self.threshold.get():

                    if not self.red_triggered:

                        self.red_triggered = True

                        self.root.after(
                            0,
                            lambda:
                            self.status.set(
                                "检测到红色，正在点击..."
                            )
                        )

                        self.click_target()

                        self.root.after(
                            0,
                            lambda:
                            self.status.set(
                                "检测到红色，已点击"
                            )
                        )

                else:

                    self.red_triggered = False

                    self.root.after(
                        0,
                        lambda:
                        self.status.set(
                            "正在检测..."
                        )
                    )

            except Exception as e:

                self.root.after(
                    0,
                    lambda err=str(e):
                    self.status.set(
                        "错误：" + err
                    )
                )

            time.sleep(
                self.interval
            )

    # =====================================================
    # 自动点击
    # =====================================================

    def click_target(self):

        x1, y1, x2, y2 = self.click_area

        x = (x1 + x2) // 2
        y = (y1 + y2) // 2

        mouse_click(
            x,
            y
        )


# =========================================================
# 框选区域
# =========================================================

class AreaSelector:

    def __init__(
        self,
        parent,
        title
    ):

        self.result = None

        self.window = tk.Toplevel(
            parent
        )

        self.window.attributes(
            "-fullscreen",
            True
        )

        self.window.attributes(
            "-alpha",
            0.30
        )

        self.window.configure(
            bg="black"
        )

        self.canvas = tk.Canvas(
            self.window,
            bg="black",
            highlightthickness=0,
            cursor="crosshair"
        )

        self.canvas.pack(
            fill="both",
            expand=True
        )

        self.start_x = None
        self.start_y = None
        self.rect = None

        self.window.bind(
            "<ButtonPress-1>",
            self.mouse_down
        )

        self.window.bind(
            "<B1-Motion>",
            self.mouse_move
        )

        self.window.bind(
            "<ButtonRelease-1>",
            self.mouse_up
        )

        self.window.bind(
            "<Escape>",
            self.cancel
        )

        width = self.window.winfo_screenwidth()

        self.canvas.create_text(
            width // 2,
            30,
            text=title +
                 "    （拖动鼠标框选，ESC取消）",
            fill="white",
            font=(
                "Microsoft YaHei",
                16,
                "bold"
            )
        )

        self.window.grab_set()

        self.window.wait_window()

    def mouse_down(self, event):

        self.start_x = event.x_root
        self.start_y = event.y_root

        if self.rect:

            self.canvas.delete(
                self.rect
            )

        self.rect = self.canvas.create_rectangle(
            event.x,
            event.y,
            event.x,
            event.y,
            outline="red",
            width=3
        )

    def mouse_move(self, event):

        if self.rect:

            self.canvas.coords(
                self.rect,
                self.start_x,
                self.start_y,
                event.x_root,
                event.y_root
            )

    def mouse_up(self, event):

        end_x = event.x_root
        end_y = event.y_root

        x1 = min(
            self.start_x,
            end_x
        )

        y1 = min(
            self.start_y,
            end_y
        )

        x2 = max(
            self.start_x,
            end_x
        )

        y2 = max(
            self.start_y,
            end_y
        )

        if (
            x2 - x1 < 5
            or
            y2 - y1 < 5
        ):

            return

        self.result = (
            int(x1),
            int(y1),
            int(x2),
            int(y2)
        )

        self.window.destroy()

    def cancel(self, event=None):

        self.result = None

        self.window.destroy()


# =========================================================
# 程序入口
# =========================================================

if __name__ == "__main__":

    root = tk.Tk()

    app = ColorAutoClicker(
        root
    )

    root.mainloop()
