(() => {
  const notice = document.querySelector("#receipt");
  const read = id => JSON.parse(document.getElementById(id).textContent);
  const pending = new Map();
  const availability = document.getElementById("entry-availability");
  let unavailable = false;
  const wait = time => new Promise(resolve => window.setTimeout(resolve, time));

  function display(node, state, message) {
    node.dataset.state = state;
    node.textContent = message;
    node.hidden = false;
  }

  async function follow(url, next) {
    if (pending.has(url)) return;
    pending.set(url, true);
    for (let attempt = 0; attempt < 20; attempt += 1) {
      await wait(1500);
      try {
        const response = await fetch(url, {cache: "no-store"});
        if (response.status === 404) {
          display(notice, "error", "申报入口已变更，请返回重新打开");
          return;
        }
        if (!response.ok) continue;
        const result = await response.json();
        display(notice, result.state, result.label);
        if (result.state !== "pending") {
          if (next) window.location.replace(next);
          return;
        }
      } catch {
        display(notice, "pending", "云端已收 · 等待重新连接");
      }
    }
    pending.delete(url);
    const refresh = document.createElement("a");
    refresh.className = "outline";
    refresh.href = next || location.href;
    refresh.textContent = "查看接收状态";
    notice.append(" ", refresh);
  }

  const motion = document.querySelector("#motion-sheet");
  if (motion) {
    const form = motion.querySelector("form");
    const table = read("dd-table");
    let active;
    function updateDD() {
      const code = form.elements.code.value;
      const factor = table[code];
      const value = active.dataset.code === code && active.dataset.dd ? active.dataset.dd :
        (active.dataset.sex ? factor?.[active.dataset.sex] : (factor?.M === factor?.F ? factor?.M : null));
      motion.querySelector("#difficulty").textContent = value || "—";
    }
    form.elements.code.addEventListener("change", updateDD);
    document.querySelectorAll("[data-motion]").forEach(button => button.addEventListener("click", () => {
      active = button;
      const {motion: row, revision, name, unit, code, ramp, right} = button.dataset;
      const stage = document.querySelector("#stage-form select").selectedOptions[0].textContent;
      motion.querySelector("#person-name").textContent = name;
      motion.querySelector("#person-unit").textContent = unit + " · " + stage;
      if (crypto.randomUUID) form.elements.operation.value = crypto.randomUUID();
      form.elements.row.value = row;
      form.elements.revision.value = revision;
      form.elements.code.value = code;
      form.elements.ramp.value = ramp;
      if (form.elements.right_ramp) form.elements.right_ramp.value = right;
      form.querySelector(".form-error").hidden = true;
      updateDD();
      motion.showModal();
    }));
  }

  const picker = document.querySelector("#pick-sheet");
  if (picker) {
    const candidates = read("entry-candidates");
    const search = picker.querySelector("#candidate-search");
    const scope = picker.querySelector("#candidate-scope");
    const list = picker.querySelector("#candidate-list");
    const unit = document.querySelector(".event-unit strong").textContent;
    let slot;
    function draw() {
      const term = search.value.trim().toLocaleLowerCase();
      const taken = Array.from(document.querySelectorAll("[data-slot] input")).map(input => input.value);
      const options = candidates.filter(person => ((scope && scope.value === "all") || person.unit === unit) &&
        (!term || [person.name, person.unit, person.bib].some(value => value.toLocaleLowerCase().includes(term))));
      list.replaceChildren();
      options.forEach(person => {
        const choice = document.createElement("button");
        const bib = document.createElement("span");
        const info = document.createElement("span");
        const name = document.createElement("strong");
        const caption = document.createElement("small");
        choice.type = "button";
        choice.className = "member pick-row";
        choice.disabled = taken.includes(person.id) ||
          (slot.dataset.slot.endsWith("替补") && slot.dataset.slot.length === 3 && !slot.dataset.slot.startsWith(person.gender));
        bib.className = "bib";
        bib.textContent = person.bib;
        info.className = "row-name";
        name.textContent = person.name;
        caption.textContent = [person.gender, person.unit].join(" · ");
        info.append(name, caption);
        choice.append(bib, info);
        choice.addEventListener("click", () => setPicked(person));
        list.append(choice);
      });
      if (!options.length) list.textContent = "没有匹配的运动员";
    }
    function setPicked(person) {
      slot.querySelector("input").value = person ? person.id : "";
      const label = slot.querySelector("[data-picked]");
      label.replaceChildren();
      if (person) {
        const name = document.createElement("strong");
        const unit = document.createElement("small");
        name.textContent = person.name;
        unit.textContent = person.unit;
        label.append(name, unit);
      }
      slot.querySelector("button").textContent = person ? "更换" : "选择队员";
      picker.close();
    }
    document.querySelectorAll("[data-pick]").forEach(button => button.addEventListener("click", () => {
      slot = button.closest("[data-slot]");
      search.value = "";
      if (scope) scope.value = "own";
      draw();
      picker.showModal();
    }));
    search.addEventListener("input", draw);
    scope?.addEventListener("change", draw);
    picker.querySelector("#clear-slot").addEventListener("click", () => setPicked(null));
  }

  document.querySelectorAll("[data-close]").forEach(button => button.addEventListener("click", () => button.closest("dialog").close()));
  document.querySelectorAll("[data-change]").forEach(select => select.addEventListener("change", () => select.form.requestSubmit()));
  document.querySelectorAll("[data-entry-form]").forEach(form => {
    if (crypto.randomUUID) form.elements.operation.value = crypto.randomUUID();
    form.addEventListener("submit", async event => {
      event.preventDefault();
      if (unavailable) return;
      const data = new FormData(form, event.submitter);
      const buttons = Array.from(form.querySelectorAll("button"));
      buttons.forEach(button => { button.disabled = true; });
      const feedback = form.querySelector(".form-error") || notice;
      try {
        const response = await fetch(location.pathname, {method: "POST", body: data, headers: {Accept: "application/json"}});
        const result = await response.json();
        if (!response.ok) {
          display(feedback, "error", result.label);
          return;
        }
        if (form.closest("dialog")) form.closest("dialog").close();
        display(notice, result.state, result.label);
        if (result.state === "pending") {
          history.replaceState(null, "", result.next);
          follow(result.receipt, result.next);
        } else {
          window.location.replace(result.next);
        }
      } catch {
        display(feedback, "error", "连接中断，请重新提交");
      } finally {
        buttons.forEach(button => { button.disabled = unavailable; });
      }
    });
  });
  if (notice.dataset.poll && notice.dataset.state === "pending") follow(notice.dataset.poll, location.href);

  async function refreshGate() {
    try {
      const response = await fetch("status/", {cache: "no-store"});
      if (!response.ok) {
        if (response.status === 404) closeGate("本单位申报链接已撤销");
        return;
      }
      const state = await response.json();
      if (!state.opened) closeGate(state.label);
      else if (String(state.generation) !== document.querySelector("main").dataset.entryGeneration) {
        closeGate("权限已更新，请刷新页面");
      }
    } catch {
      // Keep unsent input available so the user can retry after reconnecting.
    } finally {
      if (!unavailable) setTimeout(refreshGate, 8000);
    }
  }

  function closeGate(label) {
    unavailable = true;
    display(availability, "error", label);
    availability.className = "tag amber";
    document.querySelectorAll("[data-motion], [data-pick], [data-entry-form] button").forEach(button => {
      button.disabled = true;
    });
    const dialog = document.querySelector("dialog[open]");
    if (dialog) dialog.close();
    const refresh = document.createElement("a");
    refresh.className = "outline";
    refresh.href = location.href;
    refresh.textContent = "刷新页面";
    display(notice, "pending", label);
    notice.append(" ", refresh);
  }

  setTimeout(refreshGate, 8000);

})();
