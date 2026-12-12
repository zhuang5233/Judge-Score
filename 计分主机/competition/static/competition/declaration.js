function bindDeclarations() {
  const table = JSON.parse(document.getElementById("declarationTable").textContent);
  document.getElementById("declarationCodes").replaceChildren(...Object.keys(table).map(code => new Option(code)));
  for (const form of document.querySelectorAll(".declarationEdit")) {
    if(form.dataset.bound)continue;
    form.dataset.bound="1";
    const {code, dd, dd_category: column, dd_mode: mode, dd_for: boundCode} = form.elements;
    const notice = form.querySelector('[role="status"]');
    function sync() {
      const key = code.value.trim();
      const pair = table[key];
      const category = column?.value || form.dataset.registered;
      const value = pair && (pair[category] || (Number(pair.M) === Number(pair.F) ? pair.M : ""));
      mode.value = "auto";
      boundCode.value = key;
      dd.value = value || "";
      notice.textContent = value ? "采用动作库 DD" : "请选择栏别或填写本跳 DD";
    }
    const initialPair=table[code.value.trim()];
    const initialColumn=column?.value || form.dataset.registered;
    if(initialPair && initialPair[initialColumn])notice.textContent=(notice.textContent.trim() || "动作库")+" · 库值 "+initialPair[initialColumn];
    code.addEventListener("input", sync);
    column?.addEventListener("change", sync);
    form.querySelector("[data-restore]")?.addEventListener("click", sync);
    dd.addEventListener("input", () => {
      mode.value = "manual";
      boundCode.value = code.value.trim();
      notice.textContent = "采用管理员指定 DD";
    });
  }
}
bindDeclarations();
