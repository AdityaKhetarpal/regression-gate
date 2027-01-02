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

// The demo opens over the page. Without JavaScript the link opens the video file.
const demo = document.getElementById("demo"), video = demo.querySelector("video");
document.getElementById("watch").addEventListener("click", (e) => {
  e.preventDefault();
  demo.showModal();
  video.play().catch(() => {});
});
document.getElementById("demo-x").addEventListener("click", () => demo.close());
demo.addEventListener("click", (e) => { if (e.target === demo) demo.close(); });
demo.addEventListener("close", () => video.pause());
