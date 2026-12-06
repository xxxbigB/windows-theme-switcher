# -*- coding: utf-8 -*-
"""
日出日落自动切换 Win11 浅色/深色模式
====================================
功能：
  1. 输入城市名，程序查询该城市经纬度（首次联网，之后缓存）。
  2. 用天文算法算出今天本地的日出、日落时刻。
  3. 日出切浅色、日落切深色；只在下一次切换时刻唤醒，跨天自动重算。
  4. 界面提供一个「开机自启动」开关（写注册表实现）。
  5. 可手动强制切一次，直到下一次自动切换前有效。
  6. 单实例运行：重复双击只打开已有窗口，不会再新开一套托盘。

运行：
  python main.py
打包成 exe（spec 已包含图标、tzdata 和精简排除项）：
  pyinstaller --noconfirm 主题自动切换.spec
"""

import ctypes
import datetime
import json
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk
import winreg

# 系统托盘图标（可选依赖）。装了就有托盘，没装就退回普通窗口。
try:
    import pystray
except ImportError:
    pystray = None  # 未安装 pystray 时不启用托盘

# 用户目录图标/显示用的常量
try:
    from zoneinfo import ZoneInfo
except ImportError:  # 很老的 Python 没有 zoneinfo，会报错让用户升级
    raise SystemExit("请升级到 Python 3.11 或更高版本运行本程序")


# ============================================================
# 0. 基础工具
# ============================================================

def app_dir():
    """程序所在目录（打包成 exe 后就是 exe 所在目录）。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def resource_path(name):
    """打包后从临时解包目录取资源，开发时从脚本目录取。"""
    return os.path.join(getattr(sys, "_MEIPASS", app_dir()), name)


CONFIG_PATH = os.path.join(app_dir(), "config.json")

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "SunriseThemeSwitch"  # 自启动注册表项的名字

# Win11 深浅色注册表位置（这两个 DWORD 控制）
PERSONALIZE_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


def load_config():
    """读取 config.json，不存在就返回空字典。"""
    if not os.path.exists(CONFIG_PATH):
        return {}
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_config(cfg):
    """把配置写回 config.json。"""
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


# ============================================================
# 1. 查询城市经纬度（Open-Meteo 免费接口，无需 key）
# ============================================================

def lookup_city(name):
    """
    输入城市名，返回 dict：{city, latitude, longitude, timezone}。
    查不到或联网失败会抛异常。

    处理 Open-Meteo 接口的几个坑：
      1. 中文城市名必须带 language=zh 才能识别。
      2. 光秃秃的名字可能只匹配到同名的小镇/外国城市
         （比如"孝感"会匹配四川的孝感镇、"上海市"会匹配美国伊州的上海），
         所以对中文名额外补一个"市"再查一遍；
      3. 多写法会得到若干候选，取「在中国的结果里人口排名最靠前的」，
         最有把握是主城区。
    """
    import urllib.parse
    import urllib.request

    name = name.strip()
    if not name:
        raise ValueError("请输入城市名")

    queries = [name]
    # 中文名再补一个"市"写法，提高命中主城区的概率
    if all("一" <= ch <= "鿿" for ch in name):
        queries.append(name + "市")

    candidates = {}
    for query in queries:
        url = ("https://geocoding-api.open-meteo.com/v1/search?"
               + urllib.parse.urlencode({"name": query, "count": 8, "language": "zh"}))
        try:
            with urllib.request.urlopen(url, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception:
            continue  # 某一种写法失败就跳过，不影响其他写法
        for r in data.get("results") or []:
            key = (r.get("country"), r.get("name"),
                   round(r["latitude"], 3), round(r["longitude"], 3))
            candidates.setdefault(key, r)

    results = list(candidates.values())
    if not results:
        raise ValueError("没有找到这个城市，试试带省市名，例如：湖北孝感")

    cn = [r for r in results if r.get("country") == "中国"]
    ranked = ([r for r in cn if r.get("population")] or cn or results)
    ranked.sort(key=lambda r: r.get("population") or 0, reverse=True)
    best = ranked[0]

    return {
        "city": best["name"],
        "latitude": best["latitude"],
        "longitude": best["longitude"],
        "timezone": best.get("timezone", ""),
    }


# ============================================================
# 2. 计算今天的日出、日落时刻
# ============================================================

def get_switch_times(latitude, longitude, tz_name, day=None):
    """
    返回指定日期（默认当地今天）的 (sunrise, sunset)，都是本地时区的 datetime。
    """
    try:
        from astral import LocationInfo
        from astral.sun import sun
    except ImportError:
        raise RuntimeError("缺少 astral 库，请先运行：pip install astral tzdata")

    tz = ZoneInfo(tz_name) if tz_name else datetime.datetime.now().astimezone().tzinfo
    if day is None:
        day = datetime.datetime.now(tz).date()
    loc = LocationInfo(name="here", region="", timezone=tz,
                       latitude=latitude, longitude=longitude)
    s = sun(loc.observer, date=day, tzinfo=tz)
    return s["sunrise"], s["sunset"]


# ============================================================
# 3. 切换 / 读取系统深浅色主题
# ============================================================

HWND_BROADCAST = 0xFFFF
WM_SETTINGCHANGE = 0x001A
SMTO_ABORTIFHUNG = 0x0002


def _broadcast_theme_change():
    """广播消息，让系统立刻应用新的主题，不用重启。"""
    # 提前声明参数/返回类型，保证字符串以宽字符指针正确传入
    func = ctypes.windll.user32.SendMessageTimeoutW
    func.argtypes = [
        ctypes.c_uint, ctypes.c_uint, ctypes.c_ulong, ctypes.c_wchar_p,
        ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(ctypes.c_ulong)]
    func.restype = ctypes.c_ulong
    result = ctypes.c_ulong()
    func(HWND_BROADCAST, WM_SETTINGCHANGE, 0,
         "ImmersiveColorSet", SMTO_ABORTIFHUNG, 5000, ctypes.byref(result))


def is_dark():
    """当前是深色还是浅色（按应用主题读）。"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PERSONALIZE_KEY,
                            0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return value == 0
    except OSError:
        return False


def set_theme(dark):
    """切换系统深浅色：dark=True 深色，dark=False 浅色。"""
    light = 0 if dark else 1
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PERSONALIZE_KEY,
                        0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, "AppsUseLightTheme", 0, winreg.REG_DWORD, light)
        winreg.SetValueEx(key, "SystemUsesLightTheme", 0, winreg.REG_DWORD, light)
    _broadcast_theme_change()


def read_light_values():
    """返回 (AppsUseLightTheme, SystemUsesLightTheme)，读不到返回 None。"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PERSONALIZE_KEY,
                            0, winreg.KEY_READ) as key:
            apps, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            system, _ = winreg.QueryValueEx(key, "SystemUsesLightTheme")
            return apps, system
    except OSError:
        return None


def set_theme_if_needed(dark):
    """只在当前主题确实不是目标时才写注册表并广播；返回是否写了。"""
    want = 0 if dark else 1
    if read_light_values() == (want, want):
        return False
    set_theme(dark)
    return True


# ============================================================
# 4. 开机自启动开关（写注册表 Run 键）
# ============================================================

def _startup_command():
    """生成写进注册表的值：告诉系统开机后怎么启动本程序。"""
    cmd = sys.executable
    if getattr(sys, "frozen", False):
        # 打包后的 exe
        return '"%s" --minimized' % cmd
    else:
        # 以脚本形式运行时的启动方式（pythonw 不弹黑窗口）
        cmd = cmd.replace("python.exe", "pythonw.exe")
        return '"%s" "%s" --minimized' % (cmd, os.path.abspath(__file__))


def is_autostart():
    """自启动当前是否开启。"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY,
                            0, winreg.KEY_READ) as key:
            winreg.QueryValueEx(key, RUN_VALUE_NAME)
            return True
    except OSError:
        return False


def set_autostart(on):
    """开/关自启动。"""
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY,
                        0, winreg.KEY_SET_VALUE) as key:
        if on:
            winreg.SetValueEx(key, RUN_VALUE_NAME, 0, winreg.REG_SZ, _startup_command())
        else:
            try:
                winreg.DeleteValue(key, RUN_VALUE_NAME)
            except OSError:
                pass


# ============================================================
# 5. 主程序（GUI + 定时调度）
# ============================================================

class App:
    MAX_SLEEP_SECONDS = 1800  # 兜底自愈上限，正常按精确时刻唤醒

    def __init__(self, root):
        self.root = root
        root.title("日出日落自动切换主题")
        root.resizable(False, False)

        # ---- 字体：统一用微软雅黑UI，改善可读性 ----
        body_font = ("Microsoft YaHei UI", 10)
        root.option_add("*Font", body_font)
        try:
            style = ttk.Style(root)
            style.theme_use("vista")          # 原生Windows外观
            style.configure(".", font=body_font)
            style.configure("TButton", padding=(8, 3))
            style.configure("TCheckbutton", padding=(0, 3))
        except Exception:
            pass

        self.cfg = load_config()

        # ---- 顶部：城市输入 ----
        top = ttk.Frame(root, padding=10)
        top.pack(fill="x")
        ttk.Label(top, text="城市：").pack(side="left")
        self.city_var = tk.StringVar(value=self.cfg.get("city", ""))
        city_entry = ttk.Entry(top, textvariable=self.city_var, width=16)
        city_entry.pack(side="left", padx=5)
        self.query_button = ttk.Button(top, text="查询并更新时间", command=self.on_update_city)
        self.query_button.pack(side="left")

        # ---- 中间：当前城市、日出日落时刻、当前模式 ----
        body = ttk.Frame(root, padding=10)
        body.pack(fill="x")
        self.city_show_label = ttk.Label(body, font=("Microsoft YaHei UI", 12, "bold"), foreground="#333333",
                                         text="当前城市：（未设置）")
        self.city_show_label.pack(anchor="w")
        self.time_label = ttk.Label(body, text="请在文本框输入城市，点击「查询并更新时间」")
        self.time_label.pack(anchor="w", pady=(6, 0))
        self.mode_label = ttk.Label(body, foreground="#1a73e8")
        self.mode_label.pack(anchor="w", pady=(6, 0))

        # ---- 切换模式 + 自定义时间段 ----
        modeframe = ttk.LabelFrame(root, text="色彩切换模式", padding=(10, 6))
        modeframe.pack(fill="x", padx=10, pady=(0, 4))
        self.mode_var = tk.StringVar(value=self.cfg.get("mode", "auto"))
        ttk.Radiobutton(modeframe, text="按真实日出日落自动切换",
                        variable=self.mode_var, value="auto").pack(anchor="w")
        ttk.Radiobutton(modeframe, text="自定义时间段（浅色在区间内，其余深色）",
                        variable=self.mode_var, value="custom").pack(anchor="w")
        crow = ttk.Frame(modeframe)
        crow.pack(anchor="w", pady=(6, 0))
        ttk.Label(crow, text="浅色开始").pack(side="left")
        self.start_var = tk.StringVar(value=self.cfg.get("light_start", "07:00"))
        start_entry = ttk.Entry(crow, textvariable=self.start_var, width=6)
        start_entry.pack(side="left", padx=4)
        ttk.Label(crow, text="浅色结束").pack(side="left")
        self.end_var = tk.StringVar(value=self.cfg.get("light_end", "18:00"))
        end_entry = ttk.Entry(crow, textvariable=self.end_var, width=6)
        end_entry.pack(side="left", padx=4)
        ttk.Button(crow, text="保存并应用", command=self.on_save_custom).pack(side="left", padx=8)

        # ---- 自启动开关 ----
        self.autostart_var = tk.BooleanVar(value=is_autostart())
        ttk.Checkbutton(root, text="开机自动启动（后台切换）",
                        variable=self.autostart_var,
                        command=self.on_autostart_toggle).pack(anchor="w", padx=10)

        # ---- 手动强制按钮 ----
        btn = ttk.Frame(root, padding=10)
        btn.pack(fill="x")
        ttk.Button(btn, text="立即切换为浅色", command=lambda: self.manual_set(False)).pack(side="left")
        ttk.Button(btn, text="立即切换为深色", command=lambda: self.manual_set(True)).pack(side="left", padx=5)
        hint_label = ttk.Label(root, text="（手动切换只维持到下一次自动切换，之后自动恢复）",
                               foreground="gray")
        hint_label.pack(anchor="w", padx=10)

        # ---- 状态 ----
        self.status_label = ttk.Label(root, padding=(10, 0, 10, 10), foreground="gray")
        self.status_label.pack(fill="x")

        # 运行状态
        self.city_name = self.cfg.get("city", "")
        self.lat = self.cfg.get("latitude")
        self.lon = self.cfg.get("longitude")
        self.tz = self.cfg.get("timezone", "")
        self.sunrise = None
        self.sunset = None
        self.last_day = None
        self.manual_until = None     # 手动覆盖的截止时刻，之前不自动改
        self._timer_id = None
        self._sun_cache = {}         # {date: (sunrise, sunset)}
        self._sun_error = None
        self._tray_ok = False
        self._querying = False
        self._lookup_queue = queue.Queue()
        # 切换模式：auto=按真实日出日落 / custom=自定义时间段
        self.mode = self.cfg.get("mode", "auto")
        self.light_start = self._parse_time(self.cfg.get("light_start", "07:00"))
        self.light_end = self._parse_time(self.cfg.get("light_end", "18:00"))
        if self.light_start is None:
            self.light_start = 7 * 60
        if self.light_end is None:
            self.light_end = 18 * 60
        self.mode_var.set(self.mode)

        if self.mode == "auto":
            self._recompute_times()
        self.apply_now()
        self.refresh_labels()

        # ---- 系统托盘 ----
        self._setup_tray()
        self._fit_window()

        # 若以 --minimized 启动（开机自启动），直接藏在托盘里，不弹窗口
        if "--minimized" in sys.argv and self._tray_ok:
            self.root.withdraw()

        # 初始状态全部确定后再排第一次唤醒
        self.schedule_next()

    def _fit_window(self):
        """高 DPI 下保证窗口足够宽，右侧控件不被截断。"""
        try:
            dpi = ctypes.windll.user32.GetDpiForWindow(self.root.winfo_id())
        except Exception:
            dpi = 96
        if not dpi:
            dpi = 96
        scale = dpi / 96.0
        w = int(540 * scale)
        h = int(550 * scale)
        self.root.minsize(w, h)
        self.root.geometry("%dx%d" % (w, h))
        self.root.resizable(True, True)

    # ----- 城市查询 -----
    def on_update_city(self):
        if self._querying:
            return
        name = self.city_var.get().strip()
        if not name:
            messagebox.showwarning("提示", "请先输入城市名")
            return
        self._querying = True
        self.query_button.config(state="disabled")
        self.status_label.config(text="正在查询城市…")
        threading.Thread(target=self._lookup_worker, args=(name,),
                         daemon=True, name="city-lookup").start()
        self._poll_lookup()

    def _lookup_worker(self, name):
        try:
            info = lookup_city(name)
            error = None
        except Exception as e:
            info, error = None, str(e)
        self._lookup_queue.put((info, error))

    def _poll_lookup(self):
        """在主线程轮询查询结果，避免从子线程直接操作 Tk。"""
        if not self._querying:
            return
        try:
            info, error = self._lookup_queue.get_nowait()
        except queue.Empty:
            self.root.after(100, self._poll_lookup)
            return
        self._on_lookup_done(info, error)

    def _on_lookup_done(self, info, error):
        self._querying = False
        self.query_button.config(state="normal")
        if error is not None:
            messagebox.showerror("查询失败", error)
            self.refresh_labels()
            return
        self.cfg.update(info)
        save_config(self.cfg)
        self.city_name = info["city"]
        self.lat, self.lon, self.tz = info["latitude"], info["longitude"], info["timezone"]
        self._sun_cache.clear()
        self._sun_error = None
        self.last_day = None
        if self.mode == "auto":
            self._recompute_times()
        self.manual_until = None      # 取消之前的手动切换，回到当前时刻该有的模式
        self.apply_now()     # 更新后立刻切到当前时刻对应的深浅色
        self.refresh_labels()
        self.schedule_next()
        messagebox.showinfo("成功", "已定位到 %s，并已按当前时刻切换为%s模式"
                            % (info["city"], "深色" if is_dark() else "浅色"))

    # ----- 计算时刻 -----
    def _recompute_times(self, now=None):
        """没有位置信息或不是自动模式就返回 False。"""
        if self.mode != "auto" or self.lat is None or self.lon is None:
            self.sunrise = self.sunset = None
            self.last_day = None
            return False
        now = now or datetime.datetime.now().astimezone()
        times = self._sun_times_for(now.date())
        if times is None:
            self.sunrise = self.sunset = None
            self.status_label.config(text="计算日出日落失败：%s"
                                     % (self._sun_error or "未知错误"))
            return False
        self.sunrise, self.sunset = times
        self.last_day = now.date()
        return True

    def _sun_times_for(self, day):
        """取某天的日出日落，成功结果缓存；失败返回 None。"""
        if self.lat is None or self.lon is None:
            return None
        if day in self._sun_cache:
            self._sun_error = None
            return self._sun_cache[day]
        try:
            times = get_switch_times(self.lat, self.lon, self.tz, day)
        except Exception as e:
            self._sun_error = str(e)
            return None
        self._sun_error = None
        self._sun_cache[day] = times
        if len(self._sun_cache) > 3:
            for old in sorted(self._sun_cache)[:-3]:
                self._sun_cache.pop(old, None)
        return times

    def _ensure_times(self, now):
        """日期变了或还没算过时，补算当天日出日落。"""
        if self.mode == "auto" and (self.last_day != now.date() or self.sunrise is None):
            self._recompute_times(now)

    # ----- 判断现在该浅色还是深色 -----
    def desired_dark(self, now):
        # 自定义时间段模式：区间内浅色，其余深色
        if self.mode == "custom":
            return not self._in_light_interval(now)
        # 按真实日出日落
        if self.sunrise is None or self.sunset is None:
            return None
        if now < self.sunrise:
            return True    # 天亮前：深色
        if now < self.sunset:
            return False   # 白天：浅色
        return True        # 傍晚后：深色

    # ----- 自定义时间段工具 -----
    @staticmethod
    def _parse_time(s):
        """把 'HH:MM' 解析成 当天第几分钟；格式不对返回 None。"""
        try:
            hh, mm = s.strip().split(":")
            h, m = int(hh), int(mm)
            if 0 <= h <= 23 and 0 <= m <= 59:
                return h * 60 + m
        except Exception:
            return None
        return None

    @staticmethod
    def _fmt_hm(minutes):
        return "%02d:%02d" % (minutes // 60, minutes % 60)

    def _in_light_interval(self, now):
        """now 是否落在自定义浅色区间内（支持区间跨零点）。"""
        m = now.hour * 60 + now.minute
        s, e = self.light_start, self.light_end
        if s < e:
            return s <= m < e          # 普通区间：[开始, 结束)
        if s > e:
            return m >= s or m < e     # 跨零点：从"开始"到次日"结束"
        return True                     # 开始==结束：视作全天浅色

    # ----- 保存并应用切换模式 / 自定义时间 -----
    def on_save_custom(self):
        start = self._parse_time(self.start_var.get())
        end = self._parse_time(self.end_var.get())
        if start is None or end is None:
            messagebox.showerror("格式错误", "时间请用 24 小时制 HH:MM，例如 07:00、18:30")
            return
        self.mode = self.mode_var.get()
        self.light_start, self.light_end = start, end
        self.cfg.update({
            "mode": self.mode,
            "light_start": self._fmt_hm(start),
            "light_end": self._fmt_hm(end),
        })
        save_config(self.cfg)
        self.manual_until = None
        if self.mode == "auto":
            self.last_day = None
            self._recompute_times()
        self.apply_now()
        self.refresh_labels()
        self.schedule_next()
        messagebox.showinfo("已保存", "已应用%s模式" % ("自定义时间段" if self.mode == "custom" else "自动"))

    # ----- 按当前时刻立刻应用 -----
    def apply_now(self):
        now = datetime.datetime.now().astimezone()
        if self.manual_until and now < self.manual_until:
            return  # 还在手动覆盖期，不动
        self.manual_until = None
        dark = self.desired_dark(now)
        if dark is not None:
            try:
                set_theme_if_needed(dark)
            except Exception as e:
                self.status_label.config(text="切换主题失败：%s" % e)

    # ----- 手动强制一次 -----
    def manual_set(self, want_dark):
        try:
            set_theme_if_needed(want_dark)
        except Exception as e:
            self.status_label.config(text="切换主题失败：%s" % e)
            return
        now = datetime.datetime.now().astimezone()
        # 覆盖到下一次切换为止
        self.manual_until = (self._next_natural_boundary(now)
                             or now + datetime.timedelta(days=1))
        self.refresh_labels()
        self.status_label.config(text="已手动设为%s（%s 恢复自动）"
                                 % ("深色" if want_dark else "浅色",
                                    self._format_when(self.manual_until, now)))
        self.schedule_next()

    def _next_switch_custom(self, now):
        """自定义模式下，下一次浅色/深色切换时刻。"""
        today = [now.replace(hour=0, minute=0, second=0, microsecond=0),
                 now.replace(hour=0, minute=0, second=0, microsecond=0)
                 + datetime.timedelta(days=1)]
        ts = []
        for day in today:
            for m in (self.light_start, self.light_end):
                ts.append(day + datetime.timedelta(minutes=m))
        future = [t for t in ts if t > now]
        return min(future) if future else now + datetime.timedelta(days=1)

    # ----- 精确时刻调度 -----
    def _cancel_timer(self):
        if self._timer_id is not None:
            try:
                self.root.after_cancel(self._timer_id)
            except tk.TclError:
                pass
            self._timer_id = None

    def _next_natural_boundary(self, now):
        """下一次自然切换时刻；没有则返回 None。"""
        if self.mode == "custom":
            return self._next_switch_custom(now)
        if self.lat is None or self.lon is None:
            return None
        candidates = []
        today = now.date()
        for day in (today, today + datetime.timedelta(days=1)):
            times = self._sun_times_for(day)
            if times:
                candidates.extend(t for t in times if t > now)
        return min(candidates) if candidates else None

    @staticmethod
    def _next_midnight(now):
        return (now + datetime.timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0)

    def _next_wake(self, now):
        candidates = []
        if self.manual_until and self.manual_until > now:
            candidates.append(self.manual_until)
        natural = self._next_natural_boundary(now)
        if natural:
            candidates.append(natural)
        elif self.mode == "auto" and self.lat is not None and self.lon is not None:
            candidates.append(now + datetime.timedelta(hours=1))  # 计算出错后重试
        if self.root.state() not in ("withdrawn", "iconic"):
            candidates.append(self._next_midnight(now))  # 跨天刷新界面文字
        return min(candidates) if candidates else None

    def schedule_next(self):
        self._cancel_timer()
        now = datetime.datetime.now().astimezone()
        target = self._next_wake(now)
        if target is None:
            return
        delay = (target - now).total_seconds()
        delay = max(1.0, min(delay, self.MAX_SLEEP_SECONDS))
        # 多等 100ms，避免 after 截断后比边界早几微秒醒来
        self._timer_id = self.root.after(int(delay * 1000) + 100, self._on_wake)

    def _on_wake(self):
        """到点唤醒：校正状态、刷新界面、排下一次。"""
        self._timer_id = None
        now = datetime.datetime.now().astimezone()
        self._ensure_times(now)
        # 手动覆盖结束就自动恢复
        if self.manual_until and now >= self.manual_until:
            self.manual_until = None
        self.apply_now()
        if self.root.state() not in ("withdrawn", "iconic"):
            self.refresh_labels()
        self.schedule_next()

    def _next_switch_info(self, now):
        """返回 (下一次切换时刻, 是否深色)；没有则返回 None。"""
        if self.mode == "custom":
            target = self._next_switch_custom(now)
            return target, self.desired_dark(target + datetime.timedelta(seconds=1))
        if self.lat is None or self.lon is None:
            return None
        candidates = []
        today = now.date()
        for day in (today, today + datetime.timedelta(days=1)):
            times = self._sun_times_for(day)
            if not times:
                continue
            sunrise, sunset = times
            if sunrise > now:
                candidates.append((sunrise, False))
            if sunset > now:
                candidates.append((sunset, True))
        return min(candidates, key=lambda x: x[0]) if candidates else None

    @staticmethod
    def _format_when(target, now):
        if target.date() == now.date():
            return target.strftime("%H:%M")
        if target.date() == now.date() + datetime.timedelta(days=1):
            return "明天 %s" % target.strftime("%H:%M")
        return target.strftime("%m-%d %H:%M")

    # ----- 自启动开关 -----
    def on_autostart_toggle(self):
        set_autostart(self.autostart_var.get())
        self.status_label.config(text="已%s开机自启动"
                                 % ("开启" if self.autostart_var.get() else "关闭"))

    # ----- 系统托盘 -----
    def _setup_tray(self):
        """建托盘图标：点最小化或叉号藏到托盘；托盘右键可显示窗口或退出。"""
        if pystray is None or _FileIcon is None:
            # 没装 pystray，退化为普通窗口（叉号直接退出）
            self.root.protocol("WM_DELETE_WINDOW", self.root.destroy)
            return

        menu = pystray.Menu(
            # default=True 表示该菜单项是托盘图标的默认动作（Windows 上双击托盘触发）
            pystray.MenuItem("打开主窗口", self._show_from_tray, default=True),
            pystray.MenuItem("立即切换为浅色", self._menu_light),
            pystray.MenuItem("立即切换为深色", self._menu_dark),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出", self._quit_from_tray),
        )
        try:
            icon = _FileIcon("sunset_theme_switch", resource_path("sunmun.ico"),
                             "日出日落自动切换主题", menu)
            icon._assert_icon_handle()  # 提前验证图标文件，避免托盘线程里才报错
        except Exception as e:
            self.status_label.config(text="托盘初始化失败：%s" % e)
            self.root.protocol("WM_DELETE_WINDOW", self.root.destroy)
            return

        self._icon = icon
        self._tray_ok = True
        self.root.protocol("WM_DELETE_WINDOW", self._hide_to_tray)  # 点叉藏到托盘
        self.root.bind("<Unmap>", self._on_unmap)                    # 点最小化也藏到托盘
        threading.Thread(target=self._icon.run, daemon=True, name="tray").start()

    def _on_unmap(self, event):
        # 点在任务栏的「最小化」按钮时，收起窗口藏到托盘；withdraw 也会触发
        # Unmap，但那时状态是 withdrawn 而非 iconic，所以不会循环
        if self.root.state() == "iconic":
            self.root.after(0, self._hide_to_tray)

    def _hide_to_tray(self):
        self.root.withdraw()
        self.schedule_next()

    def _show_from_tray(self, icon, item):
        self.root.after(0, self._show_window)

    def _show_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        now = datetime.datetime.now().astimezone()
        self._ensure_times(now)
        self.apply_now()
        self.refresh_labels()
        self.schedule_next()

    def _menu_light(self, icon, item):
        self.root.after(0, lambda: self.manual_set(False))

    def _menu_dark(self, icon, item):
        self.root.after(0, lambda: self.manual_set(True))

    def _quit_from_tray(self, icon, item):
        self.root.after(0, self._really_quit)

    def _really_quit(self):
        self._cancel_timer()
        self._icon.stop()
        self.root.destroy()

    # ----- 刷新界面文字 -----
    def refresh_labels(self):
        now = datetime.datetime.now().astimezone()
        dark = is_dark()
        if self.city_name:
            self.city_show_label.config(text="当前城市：%s" % self.city_name)
        else:
            self.city_show_label.config(text="当前城市：（未设置）")

        if self.mode == "custom":
            self.time_label.config(
                text="自定义浅色 %s ~ %s，其余时间深色"
                % (self._fmt_hm(self.light_start), self._fmt_hm(self.light_end)))
            self.mode_label.config(text="当前模式：%s（自定义）"
                                   % ("深色" if dark else "浅色"))
        elif self.sunrise and self.sunset:
            self.time_label.config(
                text="今天日出 %s   日落 %s" % (self.sunrise.strftime("%H:%M"),
                                        self.sunset.strftime("%H:%M")))
            self.mode_label.config(text="当前模式：%s（自动）"
                                   % ("深色" if dark else "浅色"))
        elif self.city_name:
            self.time_label.config(text="日出日落计算失败，请检查 astral 库")
            self.mode_label.config(text="当前模式：%s" % ("深色" if dark else "浅色"))
        else:
            self.time_label.config(text="请在文本框输入城市，点击「查询并更新时间」")
            self.mode_label.config(text="当前模式：%s" % ("深色" if dark else "浅色"))

        if self.manual_until and now < self.manual_until:
            self.status_label.config(
                text="手动设置生效中，%s 恢复自动"
                % self._format_when(self.manual_until, now))
            return
        info = self._next_switch_info(now)
        if self._sun_error and self.mode == "auto":
            self.status_label.config(text="计算日出日落失败：%s" % self._sun_error)
        elif info:
            target, target_dark = info
            self.status_label.config(
                text="下次切换：%s → %s"
                % (self._format_when(target, now),
                   "深色" if target_dark else "浅色"))
        else:
            self.status_label.config(text="未设置城市，暂不自动切换")


def _enable_dpi_aware():
    """让 tkinter 在高分屏上也是清晰的，不会有糊字。"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # 每显示器DPI感知
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


if pystray is not None and sys.platform == "win32":
    class _FileIcon(pystray.Icon):
        """pystray 的 Windows 图标实现，直接从 .ico 文件加载，避免依赖 Pillow。"""

        def _assert_icon_handle(self):
            if self._icon_handle:
                return
            from pystray._win32 import win32
            self._icon_handle = win32.LoadImage(
                None, self.icon, win32.IMAGE_ICON, 0, 0,
                win32.LR_DEFAULTSIZE | win32.LR_LOADFROMFILE)
            if not self._icon_handle:
                raise OSError("无法加载托盘图标：%s" % self.icon)
else:
    _FileIcon = None


# ============================================================
# 6. 单实例运行（重复双击只唤出已有窗口）
# ============================================================

_SINGLE_INSTANCE_MUTEX = r"Local\SunriseThemeSwitch_Instance"
_SINGLE_INSTANCE_EVENT = r"Local\SunriseThemeSwitch_Show"
_instance_mutex = None   # 第一个实例持有，进程退出时由系统释放
_show_event = None


def _acquire_single_instance():
    """第一个实例返回 True；已有实例时通知它显示窗口并返回 False。"""
    global _instance_mutex, _show_event
    k32 = ctypes.windll.kernel32
    k32.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_wchar_p]
    k32.CreateEventW.restype = ctypes.c_void_p
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.SetEvent.argtypes = [ctypes.c_void_p]
    k32.SetEvent.restype = ctypes.c_int
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    k32.CloseHandle.restype = ctypes.c_int
    k32.GetLastError.restype = ctypes.c_uint

    # 先建事件再建 mutex，保证第二个实例一定能拿到同一个事件
    event = k32.CreateEventW(None, 0, 0, _SINGLE_INSTANCE_EVENT)
    if not event:
        return True  # 创建失败就退化为普通启动，不阻塞程序

    mutex = k32.CreateMutexW(None, 0, _SINGLE_INSTANCE_MUTEX)
    if not mutex:
        k32.CloseHandle(event)
        return True
    already_exists = k32.GetLastError() == 183  # ERROR_ALREADY_EXISTS

    if already_exists:
        if "--minimized" not in sys.argv:
            try:
                # 允许已有实例把窗口提到前台
                ctypes.windll.user32.AllowSetForegroundWindow(-1)
            except Exception:
                pass
            k32.SetEvent(event)  # 叫已有实例把窗口打开
        k32.CloseHandle(event)
        k32.CloseHandle(mutex)
        return False

    _show_event = event
    _instance_mutex = mutex
    return True


def _listen_for_show(root, app):
    """后台等待第二个实例发来的“显示窗口”信号。"""
    k32 = ctypes.windll.kernel32
    k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    k32.WaitForSingleObject.restype = ctypes.c_uint
    while True:
        try:
            if k32.WaitForSingleObject(_show_event, 0xFFFFFFFF) != 0:
                return
            root.after(0, app._show_window)
        except Exception:
            return


def main():
    _enable_dpi_aware()
    if not _acquire_single_instance():
        return
    root = tk.Tk()
    try:
        root.iconbitmap(resource_path("sunmun.ico"))
    except Exception:
        pass
    app = App(root)
    threading.Thread(target=_listen_for_show, args=(root, app),
                     daemon=True, name="show-listener").start()
    root.mainloop()


if __name__ == "__main__":
    main()
