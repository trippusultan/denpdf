#!/usr/bin/env node
/**
 * One-command local start for denPDF:
 * PostgreSQL (PGlite wire) + FastAPI engine + Next.js 15 studio.
 */
import { spawn } from "node:child_process";
import { createServer } from "node:net";
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";

const ROOT = resolve(import.meta.dirname, "..");
const PG_PORT = Number(process.env.DENPDF_PG_PORT || 54329);
const ENGINE_PORT = Number(process.env.DENPDF_ENGINE_PORT || 8765);
const WEB_PORT = Number(process.env.DENPDF_WEB_PORT || 3000);
const STORE = process.env.DENPDF_STORE || resolve(ROOT, "data/denpdf/store");

mkdirSync(resolve(ROOT, "data/denpdf"), { recursive: true });

function portOpen(port) {
  return new Promise((resolvePort) => {
    const socket = createServer();
    socket.once("error", () => resolvePort(true));
    socket.once("listening", () => {
      socket.close(() => resolvePort(false));
    });
    socket.listen(port, "127.0.0.1");
  });
}

function waitPort(port, timeoutMs = 20000) {
  const start = Date.now();
  return new Promise((resolveWait, reject) => {
    const tryOnce = async () => {
      if (await portOpen(port)) return resolveWait(true);
      if (Date.now() - start > timeoutMs) return reject(new Error(`Port ${port} did not open`));
      setTimeout(tryOnce, 250);
    };
    tryOnce();
  });
}

function run(label, command, args, extraEnv = {}) {
  const child = spawn(command, args, {
    cwd: ROOT,
    env: { ...process.env, ...extraEnv },
    stdio: "inherit",
  });
  child.on("exit", (code) => {
    if (code) console.error(`[${label}] exited ${code}`);
  });
  return child;
}

const children = [];
process.on("SIGINT", () => {
  for (const child of children) child.kill("SIGTERM");
  process.exit(0);
});
process.on("SIGTERM", () => {
  for (const child of children) child.kill("SIGTERM");
  process.exit(0);
});

if (!(await portOpen(PG_PORT))) {
  children.push(
    run("pg", "node", [resolve(ROOT, "scripts/pglite-pg.mjs")], {
      DENPDF_PG_PORT: String(PG_PORT),
    }),
  );
  await waitPort(PG_PORT);
} else {
  console.log(`[denpdf] postgres already on :${PG_PORT}`);
}

const engineEnv = {
  DENPDF_DATABASE_URL: process.env.DENPDF_DATABASE_URL || `postgresql://postgres:postgres@127.0.0.1:${PG_PORT}/postgres`,
  DENPDF_STORE: STORE,
  PYTHONPATH: resolve(ROOT, "backend"),
};

if (!(await portOpen(ENGINE_PORT))) {
  children.push(
    run(
      "engine",
      resolve(ROOT, "backend/.venv/bin/python"),
      ["-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", String(ENGINE_PORT)],
      engineEnv,
    ),
  );
  await waitPort(ENGINE_PORT);
} else {
  console.log(`[denpdf] engine already on :${ENGINE_PORT}`);
}

const startNext = process.argv.includes("--next");
if (startNext) {
  if (!(await portOpen(WEB_PORT))) {
    children.push(
      run("web", "npm", ["run", "dev", "--prefix", "web"], {
        ...engineEnv,
      }),
    );
  }
} else if (!(await portOpen(8080))) {
  children.push(run("studio", "npm", ["run", "dev"]));
}

console.log(`
denPDF is up.
  PostgreSQL  127.0.0.1:${PG_PORT}
  Engine      http://127.0.0.1:${ENGINE_PORT}/health
  Studio      http://127.0.0.1:8080/
  Store       ${STORE}
`);
