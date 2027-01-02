const $$ = (s) => [...document.querySelectorAll(s)];
const lane = document.querySelector(".lane"), tabs = $$(".tabs button");

function choose(n) {
  tabs.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.n === n)));
  $$(".panel").forEach((p) => { p.hidden = p.dataset.n !== n; });
  const b = tabs.find((x) => x.dataset.n === n);
  document.getElementById("tag").textContent = b.querySelector("span").textContent;
  // start again with the arm down, then let the edit drive up to the barrier
  lane.classList.remove("run", "go");
  void lane.offsetWidth;
  lane.classList.add("run");
  lane.classList.toggle("go", b.dataset.pass === "1");
  // on a short screen, move down just enough to show the result
  const below = document.querySelector(".panel:not([hidden]) .verdict").getBoundingClientRect().bottom + 20 - innerHeight;
  if (below > 0) scrollBy(0, below);
}
tabs.forEach((b) => b.addEventListener("click", () => choose(b.dataset.n)));
