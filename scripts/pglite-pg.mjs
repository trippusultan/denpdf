import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { PGlite } from "@electric-sql/pglite";
import { PGLiteSocketServer } from "@electric-sql/pglite-socket";

const dataDir = resolve(process.env.DENPDF_PG_DIR || "data/denpdf/pg");
mkdirSync(dataDir, { recursive: true });
const port = Number(process.env.DENPDF_PG_PORT || 54329);
const host = process.env.DENPDF_PG_HOST || "127.0.0.1";

const db = await PGlite.create(dataDir);
const server = new PGLiteSocketServer({
  db,
  host,
  port,
  maxConnections: 16,
});
await server.start();
writeFileSync("data/denpdf/pg.port", String(port));
console.log(`[denpdf-pg] PostgreSQL protocol on ${host}:${port} (${dataDir})`);
