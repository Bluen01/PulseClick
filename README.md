# PulseClick · 屏幕自动点击工具

极简亮白风格的 Windows 桌面屏幕触发自动点击工具，支持区域变化、指定颜色与画面静止三种触发模式，毫秒级触发并在点击后无感恢复光标位置。

## 核心功能

- **三大检测模式**
  - **画面变化触发**：启动时记录基准帧，监控区域像素差异超过设定灵敏度阈值（`1% ~ 80%`）即触发点击。
  - **指定颜色触发**：支持屏幕吸管实时取色与颜色容差调节，区域内目标颜色占比达标时触发。
  - **画面静止触发**：监控区域画面持续无变化达到设定时长（`5 ~ 300` 秒）后触发点击。
- **毫秒级无感归位点击**：后台快速点击目标坐标，并在毫秒级将鼠标光标自动恢复至用户当前位置（可在设置中开关）。
- **全局紧急停止热键**：默认支持 `F8`（可自定义组合键）全局快速启停监控，防止误触失控。
- **高分屏与多显示器适配**：支持 Windows Per-Monitor V2 DPI 缩放与跨屏 1:1 物理像素精准框选，支持系统托盘常驻与本地配置自动保存。

## 下载使用（Windows 桌面版）

无需配置 Python 环境，直接下载单文件绿色版即可运行：

- **最新版下载**：[PulseClick.exe](https://github.com/Bluen01/PulseClick/releases/latest/download/PulseClick.exe)

## 本地源码运行

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 启动程序
python main.py

# 3. 运行自动化测试
python tests/test_pulseclick.py
```

如需自行打包为单文件可执行程序，可安装 `pyinstaller` 后执行：

```bash
pyinstaller --noconfirm --onefile --windowed --name PulseClick --icon pulseclick.ico main.py
```
