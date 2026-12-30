"""Manage only image workers started by this backend."""
import ctypes
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import uuid


def dokan_installed():
    if sys.platform != "win32":
        return False
    system = Path(os.environ["SystemRoot"]) / "System32"
    return (system / "dokan2.dll").is_file() and (system / "drivers/dokan2.sys").is_file()


def free_letters():
    if sys.platform != "win32":
        return []
    used = ctypes.windll.kernel32.GetLogicalDrives()
    return [ch + ":" for ch in "MNOPQRSTUVWXYZDEFGHIJKL" if used and not used & (1 << (ord(ch) - 65))]


def local_path(value):
    path = Path(value)
    if not path.is_absolute() or path.drive.startswith("\\") or path.is_reserved() or ":" in path.name:
        raise ValueError("请选择本地文件的绝对路径")
    if path.is_symlink():
        raise ValueError("请选择实际文件路径")
    return path.resolve()


class Session:
    def __init__(self, image, letter):
        self.id = uuid.uuid4().hex
        self.image = image
        self.letter = letter
        self.metadata = None
        self.lock = threading.Lock()
        self.lines = queue.Queue()
        script = Path(__file__).with_name("image_worker.py")
        self.process = subprocess.Popen(
            [sys.executable, "-I", "-B", "-X", "utf8", str(script), str(image), letter],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        try:
            with self.process.stdout as stream:
                for line in stream:
                    self.lines.put(line)
        finally:
            self.lines.put(None)

    def request(self, command=None, timeout=60):
        with self.lock:
            if command is not None:
                if self.process.poll() is not None or self.process.stdin.closed:
                    raise ValueError("镜像已关闭，请刷新列表")
                self.process.stdin.write(json.dumps(command).encode("ascii") + b"\n")
                self.process.stdin.flush()
            try:
                line = self.lines.get(timeout=timeout)
            except queue.Empty:
                self.close()
                raise ValueError("镜像操作超时，已停止该镜像会话") from None
            if not line:
                raise ValueError("镜像读取进程已退出，请检查镜像和运行环境")
            result = json.loads(line)
            if "error" in result:
                raise ValueError(result["error"])
            return result

    def close(self):
        try:
            self.process.stdin.close()
        except OSError:
            pass
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()

    def describe(self):
        return dict(self.metadata, session_id=self.id, image_path=str(self.image),
                    drive_letter=self.letter, read_only=True, provider="Dissect")


class ImageSessions:
    def __init__(self):
        self.lock = threading.Lock()
        self.sessions = {}

    def mount(self, value, letter=""):
        image = local_path(value)
        if not image.is_file():
            raise ValueError("镜像文件不存在")
        letter = letter.strip().upper()
        with self.lock:
            if len(self.sessions) >= 8:
                raise ValueError("最多同时打开 8 个镜像，请先关闭一个")
            if any(s.image == image for s in self.sessions.values()):
                raise ValueError("此镜像已打开，请切换到已有会话")
            if letter:
                if not dokan_installed():
                    raise ValueError("未检测到 Dokan 2，请使用内置浏览")
                if letter not in free_letters() or any(s.letter == letter for s in self.sessions.values()):
                    raise ValueError("盘符不可用，请刷新后重选")
            session = Session(image, letter)
            self.sessions[session.id] = session
        try:
            metadata = session.request()
            with self.lock:
                if session.id not in self.sessions:
                    raise ValueError("镜像打开已取消")
                session.metadata = metadata
                return session.describe()
        except Exception:
            self._remove(session.id)
            raise

    def _remove(self, key):
        with self.lock:
            session = self.sessions.pop(key, None)
        if session:
            session.close()
        return session is not None

    def _get(self, key):
        with self.lock:
            session = self.sessions.get(key)
            if not session or session.metadata is None:
                raise ValueError("镜像会话不存在，请刷新列表")
            return session

    def listing(self, key, path, offset):
        if offset < 0:
            raise ValueError("无效的目录偏移量")
        return self._get(key).request(dict(op="list", path=path, offset=offset))

    def analyze(self, key, params):
        return self._get(key).request(dict(op="analysis", params=params))

    def export(self, key, path, output):
        session = self._get(key)
        dest = local_path(output)
        with self.lock:
            if dest.drive and any(dest.drive.upper() == s.letter for s in self.sessions.values()):
                raise ValueError("不能导出到只读镜像盘")
        if dest.exists():
            raise ValueError("目标文件已存在，请选择新的文件名")
        # Keep partial output private even if the worker times out or stops.
        with tempfile.TemporaryDirectory(dir=dest.parent) as folder:
            temp = Path(folder) / "data"
            result = session.request(dict(op="export", path=path, output=str(temp)), timeout=3600)
            if os.name == "nt":
                temp.rename(dest)  # Windows refuses existing targets
            else:
                os.link(temp, dest)
            return {"output": str(dest), "size": result["size"]}

    def dismount(self, key):
        if not self._remove(key):
            raise ValueError("只能关闭本工具箱打开的镜像")

    def close_all(self):
        with self.lock:
            keys = list(self.sessions)
        return [key for key in keys if self._remove(key)]

    def status(self):
        with self.lock:
            sessions = [s for s in self.sessions.values() if s.metadata is not None]
        mounted = []
        for session in sessions:
            active = session.process.poll() is None
            if active and session.letter and not session.lock.locked():
                try:
                    active = session.request({"op": "status"}, timeout=5)["active"]
                except (OSError, ValueError):
                    active = False
            if active:
                mounted.append(session.describe())
            else:
                self._remove(session.id)
        return {"provider": "Dissect", "dokan": dokan_installed(), "available_drives": free_letters(),
                "mounted": mounted, "read_only": True}
