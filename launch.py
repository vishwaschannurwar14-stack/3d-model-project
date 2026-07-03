#!/usr/bin/env python3
"""3D Room Scanner -- Smart Launcher.
Detects local IP, starts uvicorn, waits for server ready, opens Chrome with correct flags.
"""

import os
import sys
import socket
import time
import subprocess
import shutil
import urllib.request

# Force UTF-8 output on Windows so ANSI/Unicode don't crash
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# ── ANSI colour helpers ──────────────────────────────────────────────────────
C  = "\033[96m"   # cyan
G  = "\033[92m"   # green
Y  = "\033[93m"   # yellow
R  = "\033[91m"   # red
B  = "\033[1m"    # bold
DIM = "\033[2m"
RST = "\033[0m"


def banner():
    print(f"""
{C}  +================================================================+
  |   SCAN_CORE  v3.0  —  3D Photo Scanner                        |
  |   FastAPI  |  MiDaS Depth AI  |  Three.js Mesh Viewer         |
  +================================================================+{RST}
""")


def get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def find_chrome() -> str | None:
    candidates = [
        os.path.expandvars(r"%PROGRAMFILES%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%PROGRAMFILES(X86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    return shutil.which("chrome") or shutil.which("google-chrome")


def wait_for_server(url: str, timeout: int = 45) -> bool:
    print(f"{Y}  Waiting for server", end="", flush=True)
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            urllib.request.urlopen(url, timeout=1)
            print(f"  {RST}")
            return True
        except Exception:
            print(".", end="", flush=True)
            time.sleep(0.4)
    print(f"  {RST}")
    return False


def print_connection_guide(local_ip: str):
    camera_url = f"http://{local_ip}:8000/camera"
    print(f"""
{C}  +==== PHONE SETUP (one-time, Android Chrome) =====================+{RST}

{B}  STEP 1 — Allow camera over HTTP{RST}
{DIM}  Open Chrome → address bar → chrome://flags
  Search: "insecure origins treated as secure"
  Enable → paste this URL in the box:{RST}
  {Y}  {camera_url}{RST}
{DIM}  Tap Relaunch{RST}

{B}  STEP 2 — Open camera page{RST}
{DIM}  Scan the QR code in the dashboard panel, or open:{RST}
{C}  {camera_url}{RST}

{B}  STEP 3 — Capture & send{RST}
{DIM}  Allow camera → tap Capture → tap Send to 3D Scanner{RST}

{C}  +=================================================================+{RST}
""")


def main():
    banner()

    local_ip = get_local_ip()
    dashboard_url = "http://localhost:8000/scan"
    camera_url = f"http://{local_ip}:8000/camera"

    print(f"{G}  ► Local IP  : {local_ip}{RST}")
    print(f"{G}  ► Dashboard : {dashboard_url}{RST}")
    print(f"{G}  ► Camera    : {camera_url}{RST}")

    print_connection_guide(local_ip)

    # Start uvicorn
    project_dir = os.path.dirname(os.path.abspath(__file__))
    print(f"{C}  Starting uvicorn server...{RST}")
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "main:app",
         "--host", "0.0.0.0", "--port", "8000"],
        cwd=project_dir,
    )

    if not wait_for_server("http://localhost:8000/api/status", timeout=60):
        print(f"{R}  ERROR: Server did not start in time.{RST}")
        server.terminate()
        sys.exit(1)

    print(f"{G}  ✓  Server is online{RST}")

    # Open dashboard in Chrome (app mode = no browser chrome, clean window)
    chrome = find_chrome()
    profile_dir = os.path.join(
        os.environ.get("TEMP", os.path.expanduser("~")),
        "3dscanner_dashboard_profile"
    )

    if chrome:
        print(f"{C}  Opening dashboard in Chrome (app mode)...{RST}")
        subprocess.Popen([
            chrome,
            f"--app={dashboard_url}",
            f"--user-data-dir={profile_dir}",
            "--window-size=1600,950",
            "--window-position=0,0",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-features=TranslateUI",
        ])
    else:
        import webbrowser
        webbrowser.open(dashboard_url)
        print(f"{Y}  Chrome not found — opened default browser.{RST}")

    print(f"""
{G}  ✓  Dashboard launched{RST}
{DIM}  ─────────────────────────────────────────────────────────────
  Press Ctrl+C here to stop the server cleanly.
  ─────────────────────────────────────────────────────────────{RST}
""")

    try:
        server.wait()
    except KeyboardInterrupt:
        print(f"\n{Y}  Shutting down server...{RST}")
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
        print(f"{G}  Goodbye.{RST}\n")


if __name__ == "__main__":
    main()
