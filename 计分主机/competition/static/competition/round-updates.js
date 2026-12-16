function watchRoundEvents(address, {changed, disconnected, unpaired}) {
  let feed, probe, retry;
  let expired = false;
  const once = new URL(address, location.origin);
  once.searchParams.set("once", "1");

  function stop() {
    clearTimeout(retry);
    feed?.close();
    feed = null;
    probe?.abort();
    probe = null;
  }

  function expire() {
    expired = true;
    stop();
    unpaired();
  }

  async function checkSession() {
    if (probe) return;
    const controller = new AbortController();
    probe = controller;
    const timeout = setTimeout(() => controller.abort(), 5000);
    try {
      const response = await fetch(once, {cache: "no-store", signal: controller.signal});
      if (controller !== probe) return;
      if (response.redirected || response.status === 401 || response.status === 403) {
        expire();
      } else if (response.ok) {
        const state = await response.json();
        if (controller === probe) changed(state);
      }
    } catch {
      // EventSource reconnects after a transport failure.
    } finally {
      clearTimeout(timeout);
      if (controller === probe) probe = null;
    }
  }

  function start() {
    clearTimeout(retry);
    if (document.hidden || expired || feed) return;
    const source = new EventSource(address);
    feed = source;
    source.onmessage = event => {
      if (feed !== source) return;
      probe?.abort();
      probe = null;
      changed(JSON.parse(event.data));
    };
    source.addEventListener("unpaired", expire);
    source.onerror = async () => {
      if (feed !== source) return;
      disconnected();
      await checkSession();
      if (feed === source && source.readyState === EventSource.CLOSED) {
        stop();
        retry = setTimeout(start, 1000);
      }
    };
  }

  document.addEventListener("visibilitychange", () => document.hidden ? stop() : start());
  window.addEventListener("offline", () => {
    stop();
    disconnected();
    retry = setTimeout(start, 1000);
  });
  window.addEventListener("online", start);
  window.addEventListener("pagehide", stop);
  window.addEventListener("pageshow", event => { if (event.persisted) start(); });
  start();
}

function watchRound(round, changed, disconnected) {
  watchRoundEvents("/live/" + round + "/", {
    changed: cursor => { if (Number.isSafeInteger(cursor)) changed(cursor); },
    disconnected,
    unpaired: disconnected,
  });
}
