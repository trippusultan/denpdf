#!/bin/sh
set -eu
cd /workspace
node scripts/preview.mjs stop || true

if ! curl -sf -o /dev/null --max-time 1 http://127.0.0.1:54329/ 2>/dev/null; then
  if ! python3 - <<'PY'
import socket
s=socket.socket(); s.settimeout(0.3)
try:
    s.connect(("127.0.0.1", 54329)); print("up")
except Exception:
    raise SystemExit(1)
finally:
    s.close()
PY
  then
    node scripts/pglite-pg.mjs >>/tmp/denpdf-pg.log 2>&1 &
  fi
fi

if ! python3 - <<'PY'
import socket
s=socket.socket(); s.settimeout(0.3)
try:
    s.connect(("127.0.0.1", 8765))
except Exception:
    raise SystemExit(1)
finally:
    s.close()
PY
then
  PYTHONPATH=/workspace/backend \
    DENPDF_DATABASE_URL="${DENPDF_DATABASE_URL:-postgresql://postgres:postgres@127.0.0.1:54329/postgres}" \
    DENPDF_STORE="${DENPDF_STORE:-/workspace/data/denpdf/store}" \
    /workspace/backend/.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8765 --reload --reload-dir /workspace/backend/app \
    >>/tmp/denpdf-engine.log 2>&1 &
fi

if curl -sf -o /dev/null --max-time 2 http://127.0.0.1:8080/; then
  exit 0
fi
npm run dev >>/tmp/app-startup.log 2>&1 &
