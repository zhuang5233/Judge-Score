const terminal = document.querySelector("[data-terminal-live]");
const connection = document.getElementById(terminal.dataset.connection);
let latest;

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

function updateTerminal() {
  if (!latest) return;
  if (latest.operator !== Number(terminal.dataset.operator)) {
    rejoinTerminal();
    return;
  }
  connection.textContent = "已连接计分主机";
  if (document.querySelector(".formFeedback[open], #card[aria-busy=true], #card [type=submit]:disabled")) return;
  if (latest.round !== Number(terminal.dataset.round)) {
    location.replace(terminal.dataset.prefix + "/?round=" + latest.round);
    return;
  }
  if (latest.cursor !== Number(terminal.dataset.cursor)
      && !document.querySelector('#terminalReplay[open], input[name="reason"]:focus')) {
    location.reload();
  }
}

document.addEventListener("close", updateTerminal, true);
document.getElementById("card")?.addEventListener("score-submit-finished", updateTerminal);

watchRoundEvents(terminal.dataset.prefix + "/live/" + terminal.dataset.round + "/?terminal=1", {
  changed: state => {
    latest = state;
    updateTerminal();
  },
  disconnected: () => {
    latest = null;
    connection.textContent = "正在重连计分主机，保留当前输入和最后画面";
  },
  unpaired: () => {
    latest = null;
    rejoinTerminal();
  },
});
