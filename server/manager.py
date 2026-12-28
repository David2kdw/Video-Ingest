"""Private, single-user Windows manager. No web listener or credentials in process arguments."""

import json
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

import pywintypes

from server import tunnel
from server.config import PROJECT_ROOT, Settings
from server.processing.process import contain_windows
from server.storage.store import Store
from server.vault import atomic, home, set_id, set_key

DATA = PROJECT_ROOT / ".runtime/live"
PREFS = home() / "options.json"
NAME = "Video-Ingest · 私人视频工作台"


def read(path):
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError):
        return {}


def gpu():
    try:
        result = subprocess.run(
            ["nvidia-smi.exe", "--query-gpu=name,memory.used,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
            timeout=4,
            check=True,
        )
        name, used, total = result.stdout.decode().splitlines()[0].split(", ")
        return f"{name}     {used} / {total} MiB"
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return "未检测到 NVIDIA 状态"


class Controller:
    def __init__(self):
        self.child = self.job = None
        self.store = Store(Settings(data_dir=DATA))

    def alive(self):
        return self.child is not None and self.child.poll() is None

    def start(self):
        if self.alive():
            return
        self.stop()
        (home() / "run.url").unlink(missing_ok=True)
        self.child = subprocess.Popen(
            **tunnel.launch_args("run"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        self.job = contain_windows(self.child)

    def stop(self):
        if self.job:
            self.job.Close()
            self.job = None
        if self.child:
            self.child.wait(timeout=8)
            self.child = None

    def rows(self):
        db = self.store.db
        jobs = db.execute(
            "SELECT j.id,j.stage,j.status,j.completed,j.request,j.errors,a.download_bytes FROM jobs j "
            "JOIN assets a ON j.asset_id=a.id WHERE j.owner='private' ORDER BY j.created DESC LIMIT 40"
        )
        result = []
        for row in jobs:
            errors = json.loads(row[5])
            result.append(
                (
                    row[0],
                    row[0][-9:],
                    row[2],
                    row[1],
                    f"{len(json.loads(row[3]))}/{len(json.loads(row[4])['need'])}",
                    f"{row[6] / 1048576:.1f}",
                    errors[0]["code"] if errors else "",
                )
            )
        assets = db.execute(
            "SELECT a.id,a.metadata,a.expires,COALESCE(SUM(b.size),0) FROM assets a "
            "LEFT JOIN artifacts b ON a.id=b.asset_id WHERE a.owner='private' AND a.deleted=0 "
            "GROUP BY a.id ORDER BY a.created DESC"
        )
        return result, [
            (
                a,
                a[-9:],
                json.loads(m).get("title", "")[:55],
                f"{size / 1048576:.1f}",
                time.strftime("%m-%d %H:%M", time.localtime(t)),
            )
            for a, m, t, size in assets
        ]


class Manager:
    def __init__(self, root, signals):
        self.root, self.signals = root, signals
        self.control = Controller()
        self.events = queue.Queue()
        self.running = False
        self.wanted = False
        self.retries = 0
        self.logfile = home() / "manager.log"
        root.title(NAME)
        root.geometry("920x650")
        root.minsize(820, 590)
        root.configure(bg="#112b36")
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(".", font=("Microsoft YaHei UI", 10), background="#f4f7f7", foreground="#193543")
        style.configure("Treeview", rowheight=30, background="white", fieldbackground="white")
        style.configure("TButton", padding=(12, 7))
        style.configure("TNotebook.Tab", padding=(18, 9))
        style.configure("Accent.TButton", background="#11776c", foreground="white")
        style.map("Accent.TButton", background=[("active", "#0c665c")])
        head = tk.Frame(root, bg="#112b36", padx=24, pady=18)
        head.pack(fill="x")
        tk.Label(head, text="Video-Ingest", font=("Segoe UI", 19, "bold"), bg="#112b36", fg="white").pack(
            side="left"
        )
        self.badge = tk.Label(
            head, text="正在检查", font=("Microsoft YaHei UI", 11), bg="#112b36", fg="#80e5ca"
        )
        self.badge.pack(side="right")
        body = ttk.Frame(root, padding=(22, 15))
        body.pack(fill="both", expand=True)
        self.status = ttk.Label(body, text="读取设备状态…", justify="left")
        self.status.pack(anchor="w")
        actions = ttk.Frame(body)
        actions.pack(fill="x", pady=12)
        for name, func in [
            ("启动", self.start),
            ("停止", self.stop),
            ("重启", self.restart),
            ("连接诊断", self.diagnose),
            ("打开授权目录", self.inbox),
            ("查看盲测答案", self.truth),
        ]:
            ttk.Button(
                actions, text=name, command=func, style="Accent.TButton" if name == "启动" else "TButton"
            ).pack(side="left", padx=(0, 8))
        self.book = ttk.Notebook(body)
        self.book.pack(fill="both", expand=True)
        self.jobs = self.table(
            "处理任务",
            ["任务", "状态", "阶段", "产物", "累计传输 MiB", "错误"],
            [105, 130, 150, 65, 110, 200],
            "取消所选任务",
            self.cancel,
        )
        self.assets = self.table(
            "视频缓存", ["编号", "视频", "MiB", "到期时间"], [105, 440, 90, 125], "删除所选缓存", self.delete
        )
        tab = ttk.Frame(self.book, padding=18)
        self.book.add(tab, text="本机配置")
        self.tid = tk.StringVar(
            value=(home() / "tunnel.id").read_text() if (home() / "tunnel.id").exists() else ""
        )
        self.key = tk.StringVar()
        options = read(PREFS)
        self.mode = tk.StringVar(value=options.get("mode", "float16"))
        self.allow = tk.BooleanVar(value=options.get("inbox", False))
        self.cookies = tk.BooleanVar(value=options.get("cookies", False))
        for i, (label, var) in enumerate([("Tunnel ID", self.tid), ("Restricted Key", self.key)]):
            ttk.Label(tab, text=label).grid(row=i, column=0, pady=8, sticky="w")
            ttk.Entry(tab, textvariable=var, show="*" if i else "", width=54).grid(
                row=i, column=1, sticky="w"
            )
        for i, msg in [
            (2, "密钥留空沿用本机 DPAPI 保存值。仅需 Tunnels Read + Use。"),
            (4, "float16 使用 GPU，int8_float16 节省显存，int8 使用 CPU。"),
        ]:
            ttk.Label(tab, text=msg).grid(row=i, column=1, sticky="w")
        ttk.Label(tab, text="语音识别").grid(row=3, column=0, sticky="w")
        ttk.Combobox(
            tab, textvariable=self.mode, state="readonly", values=["float16", "int8_float16", "int8"]
        ).grid(row=3, column=1, sticky="w", pady=10)
        ttk.Checkbutton(tab, text="允许通过 local:文件名 读取 inbox 内的视频", variable=self.allow).grid(
            row=5, column=1, pady=(12, 0), sticky="w"
        )
        ttk.Checkbutton(
            tab, text="允许使用本机单独保存的平台 Cookie（默认关闭）", variable=self.cookies
        ).grid(row=6, column=1, sticky="w")
        ttk.Button(tab, text="保存并重启", command=self.save).grid(row=7, column=1, sticky="w", pady=12)
        self.logs = tk.Text(
            self.book, bg="#152e39", fg="#d7f6f2", font=("Microsoft YaHei UI", 10), padx=15, pady=12
        )
        self.book.add(self.logs, text="诊断日志")
        if self.logfile.exists():
            self.logs.insert("end", self.logfile.read_text(encoding="utf8")[-6000:])
        self.note = ttk.Label(body, text="就绪")
        self.note.pack(anchor="w", pady=(10, 0))
        root.protocol("WM_DELETE_WINDOW", self.quit)
        self.next_poll = 0
        if self.tid.get() and (home() / "runtime.dpapi").exists():
            self.start()
        else:
            self.book.select(tab)
            self.log("请先在本机配置 Tunnel。")
        self.tick()

    def table(self, title, names, widths, action, callback):
        tab = ttk.Frame(self.book, padding=8)
        self.book.add(tab, text=title)
        tree = ttk.Treeview(tab, columns=names, show="headings", height=7, selectmode="browse")
        for name, width in zip(names, widths):
            tree.heading(name, text=name)
            tree.column(name, width=width, anchor="w")
        bar = ttk.Scrollbar(tab, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=bar.set)
        ttk.Button(tab, text=action, command=callback).pack(side="bottom", anchor="w", pady=(8, 0))
        bar.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True)
        return tree

    def log(self, msg):
        line = time.strftime("%m-%d %H:%M:%S   ") + msg + "\n"
        self.note.configure(text=msg[:88])
        self.logs.insert("end", line)
        self.logs.see("end")
        if self.logfile.exists() and self.logfile.stat().st_size > 256000:
            self.logfile.replace(home() / "previous.log")
        with self.logfile.open("a", encoding="utf8") as f:
            f.write(line)

    def start(self):
        try:
            self.control.start()
            self.wanted = True
            self.badge.configure(text="等待控制面响应")
            self.log("已启动独立 Tunnel 客户端，等待连接。")
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, pywintypes.error):
            self.wanted = False
            self.log("启动失败。请检查安装、Tunnel ID 和当前账户保存的密钥。")

    def stop(self):
        self.wanted = False
        self.retries = 0
        self.control.stop()
        self.badge.configure(text="已停止")
        self.log("已停止本项目的 Tunnel 和子进程。")

    def restart(self):
        self.stop()
        self.start()

    def save(self):
        try:
            set_id(self.tid.get().strip())
            if self.key.get():
                set_key(self.key.get().strip())
            atomic(
                PREFS,
                json.dumps(
                    {"mode": self.mode.get(), "inbox": self.allow.get(), "cookies": self.cookies.get()}
                ).encode(),
            )
        except (ValueError, OSError, pywintypes.error):
            self.log("保存失败，请检查输入。")
            return
        finally:
            self.key.set("")
        self.restart()

    def inbox(self):
        (PROJECT_ROOT / "inbox").mkdir(exist_ok=True)
        os.startfile(PROJECT_ROOT / "inbox")

    def truth(self):
        files = sorted(
            (DATA / "probes").glob("probe_*/private_ground_truth.json"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        results = []
        for path in files[:8]:
            data = read(path)
            if data.get("expires_at", 0) > time.time():
                results.append(path.parent.name + "   " + data["kind"] + "\n" + json.dumps(data["truth"]))
        messagebox.showinfo(
            "仅本机核对 · 请先让模型独立回答", "\n\n".join(results) or "最近 30 分钟没有盲测记录。"
        )

    def cancel(self):
        for job in self.jobs.selection():
            self.control.store.cancel("private", job)
            self.log("已请求取消任务 " + job[-9:])

    def delete(self):
        for asset in self.assets.selection():
            if messagebox.askyesno(
                "清理缓存", "撤销该视频的访问权限并删除本地缓存？授权目录中的原件会保留。"
            ):
                self.control.store.revoke("private", asset)
                if not self.control.alive():
                    self.control.store.recover()
                self.control.store.purge_revoked()
                self.log("已撤销缓存 " + asset[-9:])

    def diagnose(self):
        self.book.select(self.logs)
        self.log("正在运行官方 doctor，输出仅保留检查项和结果。")

        def work():
            try:
                r = tunnel.doctor()
                self.events.put(
                    ("log", "doctor " + ("通过" if r["ok"] else "失败") + "  " + json.dumps(r["checks"]))
                )
            except (OSError, ValueError, subprocess.SubprocessError, pywintypes.error):
                self.events.put(("log", "诊断失败，请检查凭据和依赖。"))

        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        self.events.put(("status", (gpu(), tunnel.health() if self.control.alive() else {})))

    def tick(self):
        import win32event

        show, stop = self.signals
        if win32event.WaitForSingleObject(stop, 0) == 0:
            self.quit()
            return
        if win32event.WaitForSingleObject(show, 0) == 0:
            self.root.deiconify()
            self.root.lift()
        while not self.events.empty():
            kind, value = self.events.get()
            if kind == "log":
                self.log(value)
                continue
            self.running = False
            gpu_text, health = value
            online = self.control.alive()
            state = health.get("components", {})
            if not online:
                label = "已停止"
            elif state.get("control-plane") == "ok":
                label = "控制面已连接   ·   MCP " + state.get("mcp", "等待调用")
            else:
                label = "客户端运行中   ·   控制面 " + state.get("control-plane", "等待响应")
            self.badge.configure(text=label)
            info = read(DATA / "asr-status.json")
            active = online and time.time() - info.get("time", 0) < 10
            asr = ("模型已加载" if info.get("loaded") else "空闲") if active else "等待 MCP 会话"
            if active:
                asr += f"    {info['device']} / {info['compute']}"
                if info.get("loaded") and info.get("position"):
                    asr += f"    最近转录位置 {info['position'] / 1000:.1f} s"
            self.status.configure(
                text=f"{gpu_text}\nlarge-v3-turbo    ·    {asr}     |     关闭窗口将停止服务"
            )
        if time.monotonic() >= self.next_poll:
            self.next_poll = time.monotonic() + 2
            if self.wanted and not self.control.alive():
                self.log("客户端已退出。")
                if self.retries < 3:
                    self.retries += 1
                    self.start()
                else:
                    self.wanted = False
                    self.log("重试已停止，请运行连接诊断。")
            if not self.running:
                self.running = True
                threading.Thread(target=self.poll, daemon=True).start()
            for tree, rows in zip((self.jobs, self.assets), self.control.rows()):
                obsolete = set(tree.get_children())
                for ix, (row_id, *values) in enumerate(rows):
                    if tree.exists(row_id):
                        tree.item(row_id, values=values)
                        obsolete.remove(row_id)
                    else:
                        tree.insert("", ix, iid=row_id, values=values)
                if obsolete:
                    tree.delete(*obsolete)
        self.root.after(400, self.tick)

    def quit(self):
        self.stop()
        self.control.store.close()
        self.root.destroy()


def main():
    import win32api
    import win32event

    signals = [
        win32event.CreateEvent(None, False, False, "Local\\VideoIngest-" + name) for name in ("show", "stop")
    ]
    mutex = win32event.CreateMutex(None, True, "Local\\VideoIngest-manager-v1")
    already = win32api.GetLastError() == 183
    if "--stop" in sys.argv or already:
        win32event.SetEvent(signals[int("--stop" in sys.argv)])
        return
    home().mkdir(exist_ok=True)
    root = tk.Tk()
    Manager(root, signals)
    if "--minimized" in sys.argv:
        root.iconify()
    root.mainloop()
    win32event.ReleaseMutex(mutex)


if __name__ == "__main__":
    main()
