from __future__ import annotations

"""denPDF one-click launcher (Windows).

Bundled by PyInstaller into a single .exe. On first run it extracts a portable
Node (for the PGlite Postgres wire server and the Vite studio) beside the exe,
then boots:
  - PostgreSQL wire (PGlite)   on 127.0.0.1:54329
  - FastAPI engine             on 127.0.0.1:8765
  - Vite studio                on 127.0.0.1:8090   (8080 held by a Windows svchost)
and opens the studio in a native desktop window (pywebview / Edge WebView2).
A tray icon quits everything.

The studio runs as `vite dev` against the already-installed node_modules, so no
separate build step is needed at runtime.
"""
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import zipfile

import uvicorn
import webview
from pystray import Icon, Menu, MenuItem
from PIL import Image

# PyInstaller onefile: data files live in _MEIPASS at runtime.
BASE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))

# ROOT = the denpdf project folder (the one that holds node_modules + backend).
# onedir:  exe is at <ROOT>/dist/denpdf/denpdf.exe  -> parent of the exe's dir.
# onefile: exe is extracted anywhere; walk up until we find node_modules.
def _find_root(exe_dir: str) -> str:
    cur = os.path.abspath(exe_dir)
    if os.path.isdir(os.path.join(cur, "node_modules")):
        return cur
    # onedir layout: dist/denpdf/denpdf.exe -> look at parent dirs
    for _ in range(5):
        cur = os.path.dirname(cur)
        if os.path.isdir(os.path.join(cur, "node_modules")):
            return cur
    raise SystemExit("Could not locate the denpdf project folder (node_modules not found).")

if getattr(sys, "frozen", False):
    # Self-contained bundle: prefer node_modules/backend shipped next to the exe.
    _here = os.path.dirname(os.path.abspath(sys.executable))
    if os.path.isdir(os.path.join(_here, "node_modules")):
        ROOT = _here
    else:
        ROOT = _find_root(_here)
else:
    ROOT = os.path.dirname(os.path.abspath(__file__))
    if not os.path.isdir(os.path.join(ROOT, "node_modules")):
        ROOT = os.path.dirname(ROOT)

PG_PORT = 54329
ENGINE_PORT = 8765
STUDIO_PORT = 8090
STORE = os.path.join(ROOT, "data", "denpdf", "store")
NODE_DIR = os.path.join(ROOT, "node-portable")

procs: list[subprocess.Popen] = []
icon: Icon | None = None


def find_node() -> str | None:
    exe = os.path.join(NODE_DIR, "node.exe")
    return exe if os.path.exists(exe) else None


def extract_node() -> str:
    if find_node():
        return find_node()  # type: ignore[return-value]
    zip_path = os.path.join(BASE, "node-win-x64.zip")
    if not os.path.exists(zip_path):
        raise SystemExit("node-win-x64.zip missing from bundle")
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(NODE_DIR)
    inner = next((d for d in os.listdir(NODE_DIR) if d.startswith("node-v")), None)
    if inner:
        for name in os.listdir(os.path.join(NODE_DIR, inner)):
            shutil.move(os.path.join(NODE_DIR, inner, name), os.path.join(NODE_DIR, name))
        shutil.rmtree(os.path.join(NODE_DIR, inner))
    return find_node()  # type: ignore[return-value]


def wait_port(port: int, timeout: float = 40.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.5)
    return False


def start_services(node_exe: str) -> None:
    # 1. PostgreSQL wire (PGlite)
    procs.append(subprocess.Popen([node_exe, os.path.join(BASE, "scripts", "pglite-pg.mjs")], cwd=ROOT))
    wait_port(PG_PORT)

    # 2. Engine (FastAPI) — run in-process (the exe *is* python)
    env = dict(os.environ)
    env["DENPDF_DATABASE_URL"] = f"postgresql://postgres:***@127.0.0.1:{PG_PORT}/postgres"
    env["DENPDF_STORE"] = STORE
    env["PYTHONPATH"] = os.path.join(ROOT, "backend")
    os.environ.update(env)
    sys.path.insert(0, os.path.join(ROOT, "backend"))
    import app.main as engine_app

    threading.Thread(
        target=lambda: uvicorn.run(engine_app.app, host="127.0.0.1", port=ENGINE_PORT, log_level="warning"),
        daemon=True,
    ).start()
    wait_port(ENGINE_PORT)

    # 3. Studio (Vite dev) — uses the repo's node_modules
    env["VITE_AUTH_ENABLED"] = "false"
    procs.append(subprocess.Popen(
        [node_exe, os.path.join(ROOT, "node_modules", "vite", "bin", "vite.js"),
         "dev", "--host", "127.0.0.1", "--port", str(STUDIO_PORT)],
        cwd=ROOT, env=env,
    ))
    wait_port(STUDIO_PORT)


def open_window() -> None:
    url = f"http://127.0.0.1:{STUDIO_PORT}/"
    for _ in range(15):
        if wait_port(STUDIO_PORT, 2):
            break
        time.sleep(1)
    webview.create_window(
        "denPDF — local PDF den",
        url,
        width=1280,
        height=800,
        min_size=(900, 600),
    )
    webview.start()


def stop_all() -> None:
    for p in procs:
        try:
            p.terminate()
        except Exception:
            pass
    if icon is not None:
        icon.stop()


def build_tray() -> Icon:
    img = Image.new("RGB", (64, 64), (30, 30, 30))
    ic = Icon(
        "denpdf",
        img,
        "denPDF — local PDF den",
        Menu(
            MenuItem("Open studio window", lambda _: threading.Thread(target=open_window, daemon=True).start()),
            MenuItem("Quit denPDF", lambda _: stop_all()),
        ),
    )
    return ic


def main() -> None:
    os.makedirs(STORE, exist_ok=True)
    node_exe = extract_node()
    start_services(node_exe)
    # Tray (quit/refresh) runs in a background thread; the main thread holds the
    # native webview window so closing the window quits the app.
    global icon
    icon = build_tray()
    threading.Thread(target=icon.run, daemon=True).start()
    open_window()
    stop_all()


if __name__ == "__main__":
    main()
