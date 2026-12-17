(() => {
  const card = document.querySelector("#online-entry-admin");
  const state = card.querySelector("#online-entry-state");
  const links = card.querySelector("#online-entry-links");

  card.addEventListener("click", async event => {
    const copy = event.target.closest("[data-copy-online]");
    if (!copy) return;
    const input = copy.closest("td").querySelector("input");
    input.select();
    try {
      await navigator.clipboard.writeText(input.value);
      copy.textContent = "已复制";
    } catch {
      copy.textContent = "已选中";
    }
  });

  async function update() {
    try {
      const response = await fetch(location.href, {cache: "no-store"});
      if (!response.ok) return;
      const page = new DOMParser().parseFromString(await response.text(), "text/html");
      const nextState = page.querySelector("#online-entry-state");
      const nextLinks = page.querySelector("#online-entry-links");
      if (nextState && state.textContent !== nextState.textContent) {
        state.textContent = nextState.textContent;
        links.replaceChildren(...nextLinks.children);
      }
    } catch (error) {
      if (!(error instanceof TypeError)) throw error;
    } finally {
      setTimeout(update, 3000);
    }
  }

  setTimeout(update, 3000);
})();
document.querySelector('#online-entry-links').addEventListener('click',event=>{
  const button=event.target.closest('[data-qr]');
  if(!button)return;
  const box=document.querySelector('#teamQr');
  const area=box.querySelector('div');
  area.replaceChildren();
  new QRCode(area,{text:button.closest('td').querySelector('input').value,width:240,height:240,correctLevel:QRCode.CorrectLevel.M});
  box.showModal();
});
