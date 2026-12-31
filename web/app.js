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

const limit = document.getElementById("limit");
function setLimit() {
  document.getElementById("limit-out").textContent = `${limit.value} point${limit.value === "1" ? "" : "s"}`;
  $$(".out li").forEach((li) => {
    const stop = Number(li.dataset.lost) * 100 > Number(limit.value) * Number(li.dataset.total); // whole numbers, so no rounding
    li.className = stop ? "stop" : "";
    const r = li.querySelector(".res");
    r.textContent = stop ? "Blocked" : "Can merge";
    r.className = `res ${stop ? "stop" : "pass"}`;
  });
}
limit.addEventListener("input", setLimit);
setLimit();
