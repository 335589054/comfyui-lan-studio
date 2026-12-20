"""ComfyUI 局域网服务控制台 (Tkinter GUI).

One-click start/stop for both ComfyUI backend (127.0.0.1:8188) and the
responsive LAN Web Frontend (0.0.0.0:7880), with live logs, LAN URL copy,
path configuration, output folder shortcut, and Windows Firewall helper.
"""
from __future__ import annotations

import os
import queue
import socket
import subprocess
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext

import config as cfg_mod

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "output"
SERVER_PY = BASE_DIR / "server.py"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("223.5.5.5", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    return "127.0.0.1"


def port_alive(host: str, port: int, timeout: float = 0.6) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


def http_ok(url: str, timeout: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


class LanConsoleApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("ComfyUI 局域网控制台")
        self.root.geometry("720x530")
        self.root.minsize(640, 460)
        self.root.configure(bg="#131620")

        self.cfg = cfg_mod.get_config()
        self.comfy_port = int(self.cfg["comfy_port"])
        self.web_port = int(self.cfg["web_port"])

        self.comfy_proc: subprocess.Popen[str] | None = None
        self.web_proc: subprocess.Popen[str] | None = None
        self.reused_comfy = False
        self.log_queue: queue.Queue[str] = queue.Queue()
        self.lan_ip = get_lan_ip()
        self.lan_url = f"http://{self.lan_ip}:{self.web_port}"
        self.local_url = f"http://127.0.0.1:{self.web_port}"

        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self._poll_logs()
        self._poll_status()
        if self.cfg["comfy_root"]:
            self.log(f"已识别 ComfyUI 目录：{self.cfg['comfy_root']}")
        else:
            self.log("未自动检测到 ComfyUI 目录，请点击「设置路径」选择含 main.py 的目录。")
        self.log("控制台已就绪。点击「启动局域网服务」即可一键开启。")

    def _reload_paths(self) -> None:
        self.cfg = cfg_mod.get_config()
        self.comfy_port = int(self.cfg["comfy_port"])
        self.web_port = int(self.cfg["web_port"])

    def _build_ui(self) -> None:
        bg = "#131620"
        card = "#1c202c"
        fg = "#eef1f7"
        dim = "#9aa3b5"

        # Header
        header = tk.Frame(self.root, bg=bg, padx=18, pady=14)
        header.pack(fill="x")
        tk.Label(
            header,
            text="✦ ComfyUI 局域网服务控制台",
            bg=bg,
            fg=fg,
            font=("Microsoft YaHei UI", 15, "bold"),
        ).pack(side="left")

        # Status card
        status_frame = tk.Frame(
            self.root, bg=card, padx=16, pady=12, highlightthickness=1, highlightbackground="#2d3347"
        )
        status_frame.pack(fill="x", padx=18, pady=(0, 10))

        self.comfy_status_lbl = tk.Label(
            status_frame,
            text=f"● ComfyUI ({self.comfy_port}): 未运行",
            bg=card,
            fg=dim,
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        self.comfy_status_lbl.grid(row=0, column=0, sticky="w", padx=(0, 24))

        self.web_status_lbl = tk.Label(
            status_frame,
            text=f"● Web 前端 ({self.web_port}): 未运行",
            bg=card,
            fg=dim,
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        self.web_status_lbl.grid(row=0, column=1, sticky="w")

        tk.Label(status_frame, text="局域网访问地址：", bg=card, fg=dim, font=("Microsoft YaHei UI", 9)).grid(
            row=1, column=0, sticky="w", pady=(10, 0)
        )
        self.lan_url_entry = tk.Entry(
            status_frame,
            bg="#10131b",
            fg="#a5b4fc",
            readonlybackground="#10131b",
            insertbackground=fg,
            relief="flat",
            font=("Consolas", 11, "bold"),
            width=30,
        )
        self.lan_url_entry.insert(0, self.lan_url)
        self.lan_url_entry.configure(state="readonly")
        self.lan_url_entry.grid(row=1, column=1, sticky="w", pady=(10, 0))

        # Main controls
        ctrl = tk.Frame(self.root, bg=bg, padx=18)
        ctrl.pack(fill="x", pady=(0, 10))

        self.toggle_btn = tk.Button(
            ctrl,
            text="▶ 启动局域网服务",
            command=self.toggle_services,
            bg="#7c6cff",
            fg="#ffffff",
            activebackground="#6b5ae8",
            activeforeground="#ffffff",
            relief="flat",
            font=("Microsoft YaHei UI", 11, "bold"),
            padx=18,
            pady=9,
            cursor="hand2",
        )
        self.toggle_btn.pack(side="left", padx=(0, 8))

        btn_cfg = dict(
            bg="#262b3d",
            fg=fg,
            activebackground="#343b52",
            activeforeground="#ffffff",
            relief="flat",
            font=("Microsoft YaHei UI", 9),
            padx=10,
            pady=8,
            cursor="hand2",
        )
        tk.Button(ctrl, text="打开网页", command=lambda: webbrowser.open(self.local_url), **btn_cfg).pack(
            side="left", padx=2
        )
        tk.Button(ctrl, text="复制地址", command=self.copy_lan_url, **btn_cfg).pack(side="left", padx=2)
        tk.Button(ctrl, text="打开 output", command=self.open_output_dir, **btn_cfg).pack(side="left", padx=2)
        tk.Button(ctrl, text="设置路径", command=self.pick_comfy_root, **btn_cfg).pack(side="left", padx=2)
        tk.Button(ctrl, text="防火墙放行", command=self.add_firewall_rule, **btn_cfg).pack(side="left", padx=2)

        # Logs
        log_frame = tk.Frame(self.root, bg=bg, padx=18, pady=4)
        log_frame.pack(fill="both", expand=True)
        tk.Label(log_frame, text="运行日志", bg=bg, fg=dim, font=("Microsoft YaHei UI", 9)).pack(anchor="w")

        self.log_box = scrolledtext.ScrolledText(
            log_frame,
            bg="#0c0e14",
            fg="#cbd5e1",
            insertbackground=fg,
            relief="flat",
            font=("Consolas", 9),
            wrap="word",
            state="disabled",
            height=15,
        )
        self.log_box.pack(fill="both", expand=True, pady=(4, 12))

    def log(self, msg: str) -> None:
        ts = time.strftime("%H:%M:%S")
        self.log_queue.put(f"[{ts}] {msg}")

    def _poll_logs(self) -> None:
        try:
            while True:
                line = self.log_queue.get_nowait()
                self.log_box.configure(state="normal")
                self.log_box.insert("end", line + "\n")
                self.log_box.see("end")
                self.log_box.configure(state="disabled")
        except queue.Empty:
            pass
        self.root.after(150, self._poll_logs)

    def _stream_proc(self, proc: subprocess.Popen[str], prefix: str) -> None:
        if not proc.stdout:
            return
        for raw in proc.stdout:
            line = raw.rstrip("\r\n")
            if line:
                self.log(f"[{prefix}] {line}")

    def is_running(self) -> bool:
        c_alive = (self.comfy_proc is not None and self.comfy_proc.poll() is None) or self.reused_comfy
        w_alive = self.web_proc is not None and self.web_proc.poll() is None
        return c_alive or w_alive

    def _poll_status(self) -> None:
        c_ok = http_ok(f"http://127.0.0.1:{self.comfy_port}/system_stats", timeout=0.8)
        w_ok = port_alive("127.0.0.1", self.web_port, timeout=0.5)

        if c_ok:
            note = "运行中（复用已有）" if self.reused_comfy else "运行中"
            self.comfy_status_lbl.configure(text=f"● ComfyUI ({self.comfy_port}): {note}", fg="#34d399")
        elif self.comfy_proc and self.comfy_proc.poll() is None:
            self.comfy_status_lbl.configure(text=f"● ComfyUI ({self.comfy_port}): 启动中…", fg="#fbbf24")
        else:
            self.comfy_status_lbl.configure(text=f"● ComfyUI ({self.comfy_port}): 未运行", fg="#9aa3b5")

        if w_ok:
            self.web_status_lbl.configure(text=f"● Web 前端 ({self.web_port}): 运行中", fg="#34d399")
        else:
            self.web_status_lbl.configure(text=f"● Web 前端 ({self.web_port}): 未运行", fg="#9aa3b5")

        if self.is_running():
            self.toggle_btn.configure(text="■ 停止局域网服务", bg="#e14d4d", activebackground="#c93c3c")
        else:
            self.toggle_btn.configure(text="▶ 启动局域网服务", bg="#7c6cff", activebackground="#6b5ae8")

        self.root.after(2000, self._poll_status)

    def pick_comfy_root(self) -> None:
        chosen = filedialog.askdirectory(
            title="选择 ComfyUI 根目录（包含 main.py）",
            initialdir=self.cfg["comfy_root"] or str(BASE_DIR),
        )
        if not chosen:
            return
        cr = Path(chosen)
        if not (cr / "main.py").is_file():
            messagebox.showwarning("路径无效", f"所选目录下未找到 main.py：\n{chosen}")
            return
        updates: dict[str, str] = {"comfy_root": str(cr)}
        for py in (
            cr / ".venv" / "Scripts" / "python.exe",
            cr / ".venv" / "bin" / "python",
            cr.parent / "python_embeded" / "python.exe",
        ):
            if py.is_file():
                updates["comfy_python"] = str(py)
                break
        if (cr / "models").is_dir() and not cfg_mod.load_raw_config().get("models_dir"):
            updates["models_dir"] = str(cr / "models")
        cfg_mod.save_config(updates)
        self._reload_paths()
        self.log(f"已保存 ComfyUI 路径到 config.json：{cr}")

    def toggle_services(self) -> None:
        if self.is_running():
            self.stop_services()
        else:
            self.start_services()

    def start_services(self) -> None:
        self._reload_paths()
        comfy_root = Path(self.cfg["comfy_root"]) if self.cfg["comfy_root"] else None
        comfy_py = Path(self.cfg["comfy_python"]) if self.cfg["comfy_python"] else None
        extra_yaml = Path(self.cfg["extra_model_paths"]) if self.cfg["extra_model_paths"] else None

        if not SERVER_PY.exists():
            messagebox.showerror("错误", f"未找到前端服务脚本:\n{SERVER_PY}")
            return
        if not comfy_py or not comfy_py.is_file():
            messagebox.showerror("错误", "未找到可用的 Python 环境，请先点击「设置路径」或编辑 config.json。")
            return

        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"

        # 1. Start or reuse ComfyUI
        if port_alive("127.0.0.1", self.comfy_port):
            self.reused_comfy = True
            self.log(f"检测到端口 {self.comfy_port} 已有 ComfyUI 运行，直接复用该实例。")
            self.log("提示：如需图片自动写入工作区 output 目录，建议先关闭其它 ComfyUI 再从此启动。")
        else:
            if not comfy_root or not (comfy_root / "main.py").is_file():
                messagebox.showerror("错误", "未找到 ComfyUI main.py，请先点击「设置路径」选择 ComfyUI 目录。")
                return
            self.reused_comfy = False
            cmd = [
                str(comfy_py),
                str(comfy_root / "main.py"),
                "--listen", "127.0.0.1",
                "--port", str(self.comfy_port),
                "--output-directory", str(OUTPUT_DIR),
            ]
            if extra_yaml and extra_yaml.is_file():
                cmd.extend(["--extra-model-paths-config", str(extra_yaml)])
            self.log("正在启动 ComfyUI 后端…")
            self.comfy_proc = subprocess.Popen(
                cmd,
                cwd=str(comfy_root),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                creationflags=CREATE_NO_WINDOW,
            )
            threading.Thread(target=self._stream_proc, args=(self.comfy_proc, "ComfyUI"), daemon=True).start()

        # 2. Start LAN web server
        if port_alive("127.0.0.1", self.web_port):
            self.log(f"警告：端口 {self.web_port} 已被占用。")
        else:
            wcmd = [
                str(comfy_py),
                str(SERVER_PY),
                "--host", "0.0.0.0",
                "--port", str(self.web_port),
                "--comfy-url", f"http://127.0.0.1:{self.comfy_port}",
            ]
            self.log(f"正在启动局域网前端：{self.lan_url}")
            self.web_proc = subprocess.Popen(
                wcmd,
                cwd=str(BASE_DIR),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                creationflags=CREATE_NO_WINDOW,
            )
            threading.Thread(target=self._stream_proc, args=(self.web_proc, "Web"), daemon=True).start()

    def _terminate_proc(self, proc: subprocess.Popen[str] | None, label: str) -> None:
        if proc is None or proc.poll() is not None:
            return
        self.log(f"正在停止 {label}…")
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    def stop_services(self) -> None:
        self._terminate_proc(self.web_proc, "Web 前端")
        self.web_proc = None
        if not self.reused_comfy:
            self._terminate_proc(self.comfy_proc, "ComfyUI 后端")
            self.comfy_proc = None
        else:
            self.log("保留了外部已运行的 ComfyUI 实例，未强制关闭。")
            self.reused_comfy = False
        self.log("局域网服务已停止。")

    def copy_lan_url(self) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(self.lan_url)
        self.log(f"已复制局域网地址：{self.lan_url}")

    def open_output_dir(self) -> None:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(str(OUTPUT_DIR))
        else:
            webbrowser.open(OUTPUT_DIR.as_uri())

    def add_firewall_rule(self) -> None:
        if os.name != "nt":
            self.log("当前系统非 Windows，请手动在防火墙放行端口 " + str(self.web_port))
            return
        rule_name = f"ComfyUI-LAN-{self.web_port}"
        cmd = (
            f'netsh advfirewall firewall delete rule name="{rule_name}" >nul 2>&1 & '
            f'netsh advfirewall firewall add rule name="{rule_name}" dir=in action=allow '
            f'protocol=TCP localport={self.web_port}'
        )
        try:
            ps = f"Start-Process cmd.exe -ArgumentList '/c {cmd}' -Verb RunAs -Wait"
            subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-Command", ps],
                creationflags=CREATE_NO_WINDOW,
            )
            self.log(f"已请求管理员权限放行入站 TCP 端口 {self.web_port}。")
        except Exception as e:
            self.log(f"添加防火墙规则失败：{e}")

    def on_close(self) -> None:
        if self.web_proc is not None or (self.comfy_proc is not None and not self.reused_comfy):
            self.stop_services()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    LanConsoleApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
