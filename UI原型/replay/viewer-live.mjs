import {streamAddress} from "./local-live.mjs";

// Only the read side of this event's WebRTC session is available to the viewer.
export async function viewerLive(req, res, session, folder, event) {
  const method = req.method;
  if (!(session ? ["PATCH", "DELETE"] : ["OPTIONS", "POST"]).includes(method)) {
    res.writeHead(405).end();
    return;
  }
  const headers = {};
  for (const name of ["content-type", "if-match"]) {
    if (req.headers[name]) headers[name] = req.headers[name];
  }
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > 65536) throw Error("实时观看请求过大");
    chunks.push(chunk);
  }
  const upstream = new URL("whep" + (session ? "/" + session : ""), streamAddress(folder));
  const response = await fetch(upstream, {
    method, headers, body: size ? Buffer.concat(chunks) : undefined,
    redirect: "error", signal: AbortSignal.timeout(10000),
  });
  const result = {"Cache-Control": "no-store"};
  for (const name of ["content-type", "etag", "link", "accept-patch"]) {
    if (response.headers.has(name)) result[name] = response.headers.get(name);
  }
  if (response.headers.has("location")) {
    const target = new URL(response.headers.get("location"), upstream);
    const id = target.pathname.slice(upstream.pathname.length + 1);
    if (target.origin !== upstream.origin || target.pathname !== upstream.pathname + "/" + id || !/^[a-zA-Z0-9-]+$/.test(id)) {
      throw Error("实时观看会话无效");
    }
    result.Location = "/scoring-replay/whep/" + id + "?" + new URLSearchParams({event});
  }
  res.writeHead(response.status, result);
  res.end(Buffer.from(await response.arrayBuffer()));
}
