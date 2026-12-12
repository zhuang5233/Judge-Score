const key = "aerial-ui-v1",
  marker = JSON.stringify({ storage: "indexeddb", schema: 1 });
let handle;
function database() {
  if (!handle)
    handle = new Promise((ok, fail) => {
      const req = indexedDB.open("aerial-competition-library", 1);
      req.onupgradeneeded = () => req.result.createObjectStore("library");
      req.onsuccess = () => ok(req.result);
      req.onerror = () => fail(req.error);
    }).catch((error) => {
      handle = null;
      throw error;
    });
  return handle;
}
async function transfer(mode, record) {
  const db = await database();
  return new Promise((ok, fail) => {
    const tx = db.transaction("library", mode),
      store = tx.objectStore("library");
    const req =
      mode === "readonly"
        ? store.get("workspace")
        : store.put(record, "workspace");
    tx.oncomplete = () => ok(req.result);
    tx.onerror = () => fail(tx.error);
    tx.onabort = () => fail(tx.error);
  });
}
export async function loadEvents() {
  let value;
  try {
    value = localStorage.getItem(key);
  } catch {
    return null;
  }
  if (value !== marker) return value ? JSON.parse(value) : null;
  const workspace = await transfer("readonly");
  if (!workspace?.games) throw Error("未能读取浏览器的赛事库");
  return workspace;
}
let pending = Promise.resolve();
export function saveEvents(state) {
  const write = async () => {
    const json = JSON.stringify(state);
    if (json.length < 1500000) {
      try {
        localStorage.setItem(key, json);
        return;
      } catch {
        /* use the larger store below */
      }
    }
    await transfer("readwrite", state);
    localStorage.setItem(key, marker);
  };
  pending = pending.catch(() => {}).then(write);
  return pending;
}
