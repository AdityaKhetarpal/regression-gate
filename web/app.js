const $$ = (s) => [...document.querySelectorAll(s)];
const lane = document.querySelector(".lane"), tabs = $$(".tabs button");

function choose(n) {
  tabs.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.n === n)));
  $$(".panel").forEach((p) => { p.hidden = p.dataset.n !== n; });
  const b = tabs.find((x) => x.dataset.n === n);
  lane.classList.toggle("go", b.dataset.pass === "1");
  document.getElementById("tag").textContent = b.querySelector("span").textContent;
}
tabs.forEach((b) => b.addEventListener("click", () => choose(b.dataset.n)));
