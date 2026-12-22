// Runs on Cloudflare Pages. Forwards the permanent address to the tunnel on Tayyab's computer.
// live.py fills in ORIGIN and KEY and publishes this file each time the site starts.
const ORIGIN = "__ORIGIN__";
const KEY = "__KEY__";

const OFFLINE = `<!DOCTYPE html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Tayyab's Downloader</title><body style="font-family:Segoe UI,Arial,sans-serif;background:#0f1224;color:#f1f2f6;text-align:center;padding:18vh 20px">
<h1>Tayyab's Downloader is offline</h1><p>Please try again in a little while.</p></body></html>`;

function offline(path) {
  const headers = { "Cache-Control": "no-store", "Retry-After": "120" };
  if (path.startsWith("/api/")) {
    return Response.json({ error: "The site is offline right now. Please try again later." }, { status: 503, headers });
  }
  return new Response(OFFLINE, { status: 503, headers: { ...headers, "Content-Type": "text/html; charset=utf-8" } });
}

export default {
  async fetch(request) {
    const from = new URL(request.url);
    const to = new URL(ORIGIN);
    to.pathname = from.pathname; // set the parts one by one: the host can never come from the visitor
    to.search = from.search;
    const headers = new Headers(request.headers);
    headers.set("X-Visitor-IP", request.headers.get("CF-Connecting-IP") || "");
    headers.set("X-Proxy-Key", KEY);
    try {
      const res = await fetch(to, { method: request.method, headers, body: request.body, redirect: "manual" });
      if ([502, 504, 521, 522, 523, 530].includes(res.status)) return offline(from.pathname);
      const out = new Response(res.body, res);
      out.headers.set("Alt-Svc", "clear"); // ask browsers not to use QUIC: it fails on some connections
      return out;
    } catch {
      return offline(from.pathname);
    }
  },
};
