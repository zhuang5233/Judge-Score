// Admin tabs share the browser's HTTP/1.1 connection pool with navigation.
function watchRound(round, changed, disconnected) {
  let timer, pending, lastCursor;
  async function check() {
    if (document.hidden || pending) return;
    const request = new AbortController();
    pending = request;
    const timeout = setTimeout(() => request.abort(), 5000);
    try {
      const response = await fetch("/live/" + round + "/?once=1", {
        cache: "no-store", signal: request.signal,
      });
      if (!response.ok) throw Error("轮次更新不可用");
      const cursor = await response.json();
      if (!Number.isSafeInteger(cursor)) throw Error("轮次版本无效");
      if (pending === request && cursor !== lastCursor) {
        changed(cursor);
        lastCursor = cursor;
      }
    } catch {
      if (pending === request) {
        lastCursor = undefined;
        disconnected();
      }
    } finally {
      clearTimeout(timeout);
      if (pending === request) {
        pending = null;
        if (!document.hidden) timer = setTimeout(check, 1000);
      }
    }
  }
  function stop() {
    clearTimeout(timer);
    lastCursor = undefined;
    const previous = pending;
    pending = null;
    previous?.abort();
  }
  function resume() {
    clearTimeout(timer);
    if (!document.hidden) check();
  }
  document.addEventListener("visibilitychange", () => document.hidden ? stop() : resume());
  window.addEventListener("pagehide", stop);
  window.addEventListener("pageshow", event => { if (event.persisted) resume(); });
  resume();
}
