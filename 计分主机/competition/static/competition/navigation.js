for (const type of ["click", "focusin"]) {
  document.addEventListener(type, event => {
    for (const menu of document.querySelectorAll(".adminHeader details[open]")) {
      if (!menu.contains(event.target)) menu.open = false;
    }
  });
}
document.addEventListener("keydown", event => {
  if (event.key !== "Escape") return;
  const menu = document.querySelector(".adminHeader details[open]");
  if (!menu) return;
  event.preventDefault();
  menu.open = false;
  menu.querySelector("summary").focus();
});
