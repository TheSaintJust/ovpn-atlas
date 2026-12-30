"""OvpnManager.exe desktop launcher.

Double-clicking the exe starts the Streamlit dashboard (using the .venv
created by INSTALL.ps1) on a free local port and opens your browser.
Close the dashboard window/exe to stop it. All data stays in this folder.
"""
import ctypes
import os
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path


def _message(text):
    try:
        ctypes.windll.user32.MessageBoxW(None, text, "OVPN Manager", 0x10)
    except Exception:
        print(text)


def find_root():
    candidates = []
    env = os.environ.get("OVPN_MANAGER_ROOT")
    if env:
        candidates.append(Path(env))
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent)
        candidates.append(Path(r"D:\OVPN-Manager"))
    else:
        candidates.append(Path(__file__).resolve().parent)
    for c in candidates:
        if (c / ".venv" / "Scripts" / "python.exe").exists() and (c / "app" / "main.py").exists():
            return c
    return candidates[0]


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def main():
    root = find_root()
    venv_python = root / ".venv" / "Scripts" / "python.exe"
    dashboard = root / "app" / "main.py"
    if not venv_python.exists() or not dashboard.exists():
        _message(
            "OVPN Manager is not installed yet (no .venv / app found).\n\n"
            f"Expected project folder: {root}\n\n"
            "Run this once in PowerShell:\n"
            "  powershell -ExecutionPolicy Bypass -File .\\INSTALL.ps1\n\n"
            "Then double-click OvpnManager.exe again.")
        return 1

    port = int(os.environ.get("OVPN_MANAGER_PORT") or free_port())
    url = f"http://127.0.0.1:{port}"
    logs = root / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    log_file = open(logs / "dashboard-exe.log", "a", encoding="utf-8")
    env = dict(os.environ)
    env["STREAMLIT_BROWSER_GATHER_USAGE_STATS"] = "false"
    cmd = [str(venv_python), "-m", "streamlit", "run", str(dashboard),
           "--server.port", str(port), "--server.address", "127.0.0.1",
           "--server.headless", "true"]
    try:
        proc = subprocess.Popen(cmd, cwd=str(root), env=env,
                                stdout=log_file, stderr=subprocess.STDOUT,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception as e:
        _message(f"Could not start the dashboard:\n{e}")
        return 1

    def open_browser():
        time.sleep(3)
        try:
            webbrowser.open(url)
        except Exception:
            pass

    threading.Thread(target=open_browser, daemon=True).start()
    try:
        return proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        return 0
    finally:
        try:
            if proc.poll() is None:
                proc.terminate()
        except Exception:
            pass
        try:
            log_file.close()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
