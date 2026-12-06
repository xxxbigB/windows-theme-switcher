<div align="center">
  <img src="sunmun.png" width="120" alt="Windows Theme Switcher 图标">
  <h1>Windows Theme Switcher</h1>
  <p>日出日落自动切换 Windows 11 浅色 / 深色模式</p>

  <p>
    <img src="https://img.shields.io/badge/Windows-11-0078D6?logo=windows&logoColor=white" alt="Windows 11">
    <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+">
    <img src="https://img.shields.io/badge/License-MIT-2ea44f" alt="MIT">
    <img src="https://img.shields.io/github/v/release/xxxbigB/windows-theme-switcher?color=2ea44f&label=release" alt="release">
  </p>
</div>

> **下载**：[GitHub Releases](https://github.com/xxxbigB/windows-theme-switcher/releases/latest) · `windows-theme-switcher.exe` · Windows 11

一个常驻托盘的 Windows 11 小工具：按你所在城市的真实日出日落，或自定义时间段，
自动切换系统浅色 / 深色模式。不需要手动点，也不需要一直轮询。

## 亮点

| | |
| --- | --- |
| **按真实日出日落** | 天亮切浅色，天黑切深色，跨天自动重算 |
| **自定义时间段** | 自己定浅色区间，支持跨零点 |
| **精确到点** | 算好下一次切换时刻，到点才唤醒，不每分钟轮询 |
| **轻量常驻** | 托盘运行、开机自启、手动临时切换、单实例 |
| **省心细节** | 主题已经正确时不写注册表、不广播 |
| **城市查询** | 31 个省级行政区省会 / 首府已验证可用 |

## 30 秒上手

1. 到 [Releases](https://github.com/xxxbigB/windows-theme-switcher/releases/latest) 下载 `windows-theme-switcher.exe`。
2. 双击运行，第一次输入城市，点「查询并更新时间」。
3. 最小化或关闭窗口，程序会留在右下角托盘继续工作。
4. 右键托盘图标可以打开窗口、临时切换或退出。

<details>
<summary><b>任务管理器里为什么有两个同名进程？</b></summary>

这是 PyInstaller 单文件模式的正常结构，不是多开：

- 低占用的是启动器，负责解压并启动真正的程序；
- 高占用的是实际窗口 / 托盘 / 定时器进程。

两个进程是父子关系，单实例保护正常只有这一对。
</details>

<details>
<summary><b>重复双击 exe 会多开吗？</b></summary>

不会。程序带单实例保护，第二次启动只会打开已经在运行的主窗口，然后自己退出。
`--minimized` 重复启动会静默退出，不弹窗。
</details>

<details>
<summary><b>城市查不到怎么办？</b></summary>

城市查询使用 Open-Meteo 免费接口，中文收录不全。31 个省会 / 首府已验证；
伊犁、哈密、满洲里等个别地名的替代输入见 [说明.txt](说明.txt) 的“城市查不到怎么办”。
</details>

<details>
<summary><b>任务管理器里的内存为什么有浮动？</b></summary>

任务管理器显示的是专用工作集，会随窗口、托盘和查询状态变化；通常几十 MB。
两个同名进程分别是启动器和实际程序，见上面的说明。
</details>

## 从源码运行 / 打包

需要 Python 3.11+：

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

打包单文件 exe：

```bat
pyinstaller --noconfirm 主题自动切换.spec
```

产物在 `dist\主题自动切换.exe`。详细使用说明、城市查询替代表、自定义时间段规则
和打包说明都在 [说明.txt](说明.txt)。

## 许可证

[MIT](LICENSE)