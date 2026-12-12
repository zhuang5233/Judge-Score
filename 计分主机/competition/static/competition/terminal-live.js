const terminal = document.querySelector("[data-terminal-live]");
const connection = document.getElementById(terminal.dataset.connection);
let polling = false;

function rejoinTerminal() {
  const message = "浏览器岗位已切换或失效，请重新进入 " + terminal.dataset.role;
  connection.textContent = message;
  const receipt = document.getElementById("receipt");
  if (receipt) receipt.textContent = message;
  if (!document.querySelector(".rejoinSeat")) {
    const link = document.createElement("a");
    link.className = "btn rejoinSeat";
    link.href = terminal.dataset.rejoin;
    link.textContent = "重新进入 " + terminal.dataset.role;
    (receipt || connection).after(link);
  }
}

async function pollTerminal() {
  if (polling) return;
  polling = true;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 5000);
  try {
    const response = await fetch(terminal.dataset.prefix + "/live/" + terminal.dataset.round + "/?once=1&terminal=1", {
      credentials: "same-origin", cache: "no-store", signal: controller.signal
    });
    if (response.redirected || response.status === 401 || response.status === 403) {
      rejoinTerminal();
      return;
    }
    if (!response.ok) throw new Error("计分主机未就绪");
    const state = await response.json();
    if (state.operator !== Number(terminal.dataset.operator)) {
      rejoinTerminal();
      return;
    }
    if (document.querySelector(".formFeedback[open]")) {
      connection.textContent = "已连接计分主机";
      return;
    }
    if (state.round !== Number(terminal.dataset.round)) {
      location.replace(terminal.dataset.prefix + "/?round=" + state.round);
      return;
    }
    if (state.cursor !== Number(terminal.dataset.cursor) && !document.querySelector('input[name="reason"]:focus')) {
      location.reload();
      return;
    }
    connection.textContent = "已连接计分主机";
  } catch {
    connection.textContent = "正在重连计分主机，保留当前输入和最后画面";
  } finally {
    clearTimeout(timeout);
    polling = false;
  }
}

async function watchTerminal() {
  await pollTerminal();
  setTimeout(watchTerminal, 1000);
}

document.addEventListener("visibilitychange", () => {
  if (!document.hidden) pollTerminal();
});
watchTerminal();
