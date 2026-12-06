<div align="center">
  <img src="sunmun.png" width="120" alt="Windows Theme Switcher 图标">
  <h1>Windows Theme Switcher</h1>
  <p>日出日落自动切换 Windows 11 浅色 / 深色模式</p>

  <p>
    <img src="https://img.shields.io/badge/Windows-11-0078D6?logo=windows&logoColor=white" alt="Windows 11">
    <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+">
    <img src="https://img.shields.io/badge/License-MIT-2ea44f" alt="MIT">
    <img src="https://img.shields.io/github/v/release/xxxbigB/windows-theme-switcher?color=2ea44f&label=release" alt="release">
    <img src="https://img.shields.io/github/downloads/xxxbigB/windows-theme-switcher/total?color=blue&label=downloads" alt="downloads">
  </p>
</div>

> **下载**：[GitHub Releases](https://github.com/xxxbigB/windows-theme-switcher/releases/latest) · `windows-theme-switcher.exe` · 约 **13.7 MB** · 免安装 · Windows 11

## 它解决什么问题

Windows 11 可以手动切换浅色 / 深色，但不能按日出日落自动切。
这个工具补上这一步：天亮自动变浅色，天黑自动变深色，也可以自己指定时间段。
常驻右下角托盘，设好一次就不用再管。

适合：希望电脑跟着作息自动切换、经常晚上用电脑、又不想装大型软件的人。

## 亮点

| | |
| --- | --- |
| **按真实日出日落** | 根据你所在城市的经纬度计算，天亮切浅色、天黑切深色，跨天自动重算 |
| **自定义时间段** | 也可以自己定“浅色开始 / 结束”，支持跨零点，例如 22:00 ~ 04:00 |
| **精确到点** | 算好下一次切换时刻，到点才唤醒，不每分钟轮询 |
| **轻量省心** | 免安装单文件 exe，托盘常驻、开机自启、手动临时切换 |
| **单实例** | 重复双击 exe 不会多开，只会打开已经在托盘里的主窗口 |
| **不折腾系统** | 主题已经正确时不写注册表、不广播；不改壁纸、不改夜间模式 |

## 界面

<p align="center">
  <img src="screenshot.png" width="520" alt="主界面截图">
  <br>
  <sub>主界面（示例城市：上海）</sub>
</p>

## 体积、权限与隐私

| 项目 | 说明 |
| --- | --- |
| 下载大小 | 约 **13.7 MB**，单文件 exe |
| 安装 | **免安装**，双击即用；Windows 11 |
| 额外磁盘 | 只在 exe 同目录生成一个约 0.2 KB 的 `config.json` |
| 运行内存 | 约 **20–30 MB**（专用工作集，随窗口/托盘状态浮动） |
| 管理员权限 | **不需要**，只写当前用户自己的主题和开机启动设置 |
| 联网 | 只在查询/更换城市时访问 Open-Meteo 公开接口；日常计算日出日落不联网 |
| 账号 / 遥测 | **不需要账号，无遥测，不上传数据** |
| 会改什么 | 只切换 Windows 的应用/系统浅色与深色；**不改壁纸、不改 Night light** |

## 30 秒上手

1. 到 [Releases](https://github.com/xxxbigB/windows-theme-switcher/releases/latest) 下载 `windows-theme-switcher.exe`。
2. 双击运行；第一次输入城市，点「查询并更新时间」。
3. 最小化或关闭窗口，程序会留在右下角托盘继续工作。
4. 右键托盘图标可以打开窗口、临时切换浅色/深色或退出。

## 它是怎么工作的

- 根据城市经纬度在本地算出今天的日出、日落时刻，不需要服务器。
- 算好下一次切换时间，到点才唤醒；不是每分钟检查、也不是每分钟写注册表。
- 睡眠 / 合盖 / 改系统时间后，最多每 30 分钟做一次轻量校正。
- 城市查询只在你点「查询并更新时间」时联网，之后坐标缓存在本地。

<details>
<summary><b>任务管理器里为什么有两个同名进程？</b></summary>

这是 PyInstaller 单文件模式的正常结构，不是多开：低占用的是启动器，
负责解压并启动真正的程序；高占用的是实际窗口 / 托盘 / 定时器进程。
两者是父子关系，单实例保护正常只有这一对。
</details>

<details>
<summary><b>重复双击 exe 会多开吗？</b></summary>

不会。程序有单实例保护，第二次启动只会把已经在运行的窗口打开，然后自己退出。
`--minimized` 重复启动（例如开机自启动重复触发）会静默退出，不弹窗。
</details>

<details>
<summary><b>城市查不到怎么办？</b></summary>

城市查询使用 Open-Meteo 免费接口，中文收录不全。31 个省会 / 首府已验证；
伊犁、哈密、满洲里等个别地名的替代输入见 [说明.txt](说明.txt) 的“城市查不到怎么办”。
</details>

<details>
<summary><b>内存为什么有浮动？</b></summary>

任务管理器显示的是专用工作集，会随窗口、托盘和查询状态变化；通常几十 MB。
两个同名进程分别是启动器和实际程序，见上面的说明。
</details>

<details>
<summary><b>睡眠 / 合盖后主题没切？</b></summary>

正常情况下恢复后会立即校正，或者由 30 分钟兜底唤醒校正；
不需要一直盯着，也不影响下次日出日落切换。
</details>

<details>
<summary><b>支持 Windows 10 吗？</b></summary>

主要针对 Windows 11 开发和验证；Windows 10 未做完整测试，不保证一致。
</details>

<details>
<summary><b>怎么卸载？</b></summary>

先在程序里取消“开机自动启动”，托盘右键退出，然后删除 exe 和同目录的
`config.json` 即可。整个程序是绿色免安装的，不写系统安装目录。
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

产物在 `dist\主题自动切换.exe`。完整使用说明、城市查询替代表、自定义时间段规则
和打包说明都在 [说明.txt](说明.txt)。

## 反馈

遇到问题、想补充城市查询，或者有使用建议，欢迎在 GitHub Issues 反馈。

## 许可证

[MIT](LICENSE)