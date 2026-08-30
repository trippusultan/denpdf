/**
 * Proxy /engine/* to the local FastAPI bindery. Used by the production Nitro
 * preview (vite preview has no dev-server proxy). If the engine is down,
 * return a 200 JSON payload so the studio can show a recoverable empty state
 * without a console 404.
 */
const ENGINE = process.env.DENPDF_ENGINE_ORIGIN || "http://127.0.0.1:8765";

type ProxyEvent = {
  url: URL;
  req: Request;
};

export default async function denpdfEngineProxy(
  event: ProxyEvent,
  next: () => unknown | Promise<unknown>,
): Promise<unknown> {
  const path = event.url.pathname;
  if (!path.startsWith("/engine")) return next();

  const dest = `${ENGINE}${path.replace(/^\/engine/, "") || "/"}${event.url.search}`;
  try {
    const method = (event.req.method || "GET").toUpperCase();
    const headers = new Headers(event.req.headers);
    headers.delete("host");
    headers.delete("connection");
    const init: RequestInit & { duplex?: "half" } = { method, headers };
    if (method !== "GET" && method !== "HEAD") {
      init.body = await event.req.arrayBuffer();
      init.duplex = "half";
    }
    const upstream = await fetch(dest, init);
    const payload = await upstream.arrayBuffer();
    const out = new Headers(upstream.headers);
    out.delete("transfer-encoding");
    return new Response(payload, { status: upstream.status, headers: out });
  } catch {
    return new Response(
      JSON.stringify({
        ok: false,
        code: "unavailable",
        message: "The local engine is not reachable. Start denPDF so files stay on this machine.",
      }),
      { status: 200, headers: { "content-type": "application/json; charset=utf-8" } },
    );
  }
}
