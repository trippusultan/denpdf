# denPDF desktop app

`dist/denpdf/denpdf.exe` is a self-contained Windows desktop app. Double-click it.

What it does on first run:
- Extracts a portable Node.js next to the exe (`node-portable\`) — no install needed.
- Starts the local PostgreSQL wire server (PGlite) on `127.0.0.1:54329`.
- Starts the FastAPI engine (in-process) on `127.0.0.1:8765`.
- Starts the studio (Vite) on `127.0.0.1:8090`.
- Opens the studio in a **native desktop window** (pywebview / Edge WebView2) — not a browser tab.
  (Port 8080 is held by a Windows system service on this machine, so the studio uses 8090.)
- Shows a tray icon: **Open studio window** or **Quit denPDF**. Closing the window also quits.

Self-contained: `dist/denpdf/` bundles `node_modules`, the studio source, the Python
engine, and a portable Node. It needs no external repo files — copy the folder anywhere.
Originals stay on this machine; nothing is uploaded.

Rebuild:
```
backend/.venv/Scripts/pyinstaller --onedir --windowed --name denpdf -y \
  --add-data "node-win-x64.zip;." --add-data "node_modules;node_modules" \
  --add-data "scripts;scripts" --paths backend \
  --hidden-import app.main --hidden-import webview --hidden-import pystray --hidden-import PIL \
  launcher.py
```
then copy `index.html vite.config.ts tsconfig.json package.json public src scripts .grok`
into `dist/denpdf/` so `vite dev` has its project root.
