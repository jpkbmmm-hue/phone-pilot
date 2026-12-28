// Shows the steps and the crosshair next to the recording, copies the installation line, and shares the page.
// Without this file, and until the recording plays, the page shows all steps as done.
{
  const video = document.querySelector("video");
  const svg = document.querySelector(".phone svg");
  const steps = [...document.querySelectorAll(".log li")];
  const [ask, done] = document.querySelectorAll(".log .says");
  // seconds in the recording: when a step begins, and when it is finished
  const times = [[1.35, 2.4], [3, 4.7], [4.9, 7], [7.9, 9.1]];
  // what `phone look` listed on this screen
  const seen = [[485, 86], [270, 101], [90, 522], [270, 522], [450, 522], [270, 960], [70, 1091], [204, 1091], [337, 1091]];
  const clamp = (n) => Math.max(0, Math.min(1, n));

  const make = (parent, name, attributes, text = "") => {
    const e = document.createElementNS("http://www.w3.org/2000/svg", name);
    for (const [k, v] of Object.entries(attributes)) e.setAttribute(k, v);
    e.textContent = text;
    return parent.appendChild(e);
  };
  const tags = seen.map(([x, y]) => {
    const g = make(svg, "g", { class: "seen" });
    const w = `${x} ${y}`.length * 13 + 14, at = Math.min(x, 532 - w / 2), top = y < 1000 ? y + 26 : y - 60;
    make(g, "circle", { cx: x, cy: y, r: 16 });
    make(g, "rect", { x: at - w / 2, y: top, width: w, height: 31, rx: 5 });
    make(g, "text", { x: at, y: top + 23, style: "font-size:21px" }, `${x} ${y}`);
    return g;
  });
  const cross = make(svg, "g", { class: "cross" });
  const lines = ["edge", ""].flatMap((c) => [make(cross, "line", { class: c, x1: -9000, x2: 9000 }), make(cross, "line", { class: c, y1: -9000, y2: 9000 })]);
  const ring = make(cross, "circle", {});
  const labels = [0, 1].map(() => [make(cross, "rect", { width: 72, height: 40, rx: 7 }), make(cross, "text", {})]);

  // where the finger is: the drag from 540 to 270 took 0.8 seconds, the tap was on "Start timer"
  const finger = (t) => {
    if (t > 5.05 && t < 7) return [270, 540 - 270 * clamp((t - 5.45) / 0.8), Math.min(clamp((t - 5.05) * 6), clamp((7 - t) * 4)), t > 5.45 && t < 6.3 ? 42 : 0];
    if (t > 8.2 && t < 9.9) return [270, 960, Math.min(clamp((t - 8.2) * 6), clamp((9.9 - t) * 3)), t > 8.85 && t < 9.2 ? 34 + 90 * (t - 8.85) : 0];
  };
  const draw = (t) => {
    ask.classList.toggle("hidden", t < 0.25);
    done.classList.toggle("hidden", t < 10.2);
    steps.forEach((li, i) => {
      li.classList.toggle("hidden", t < times[i][0]);
      li.classList.toggle("ok", t >= times[i][1]);
    });
    tags.forEach((g, i) => { g.style.opacity = Math.min(clamp((t - 3.3 - i * 0.07) * 7), clamp((5 - t) * 4)); });
    const f = finger(t);
    cross.style.opacity = f ? f[2] : 0;
    if (!f) return;
    const [x, y, , r] = f;
    lines.forEach((l, i) => { for (const n of [1, 2]) l.setAttribute(i % 2 ? `x${n}` : `y${n}`, i % 2 ? x : y); });
    ring.setAttribute("cx", x); ring.setAttribute("cy", y); ring.setAttribute("r", r);
    [[x, -52, x], [document.dir === "rtl" ? 602 : -62, y, Math.round(y)]].forEach(([cx, cy, n], i) => {
      labels[i][0].setAttribute("x", cx - 36); labels[i][0].setAttribute("y", cy - 20);
      labels[i][1].setAttribute("x", cx); labels[i][1].setAttribute("y", cy + 10);
      labels[i][1].textContent = n;
    });
  };
  const loop = () => {
    if (video.paused) return;
    draw(video.currentTime);
    requestAnimationFrame(loop);
  };
  video.addEventListener("play", loop);
  document.querySelector(".play").addEventListener("click", () => (video.paused ? video.play() : video.pause()));
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches) video.play().catch(() => {});

  for (const button of document.querySelectorAll(".line button")) {
    const before = button.textContent;
    button.addEventListener("click", async () => {
      const code = button.previousElementSibling;
      try {
        await navigator.clipboard.writeText(code.textContent.trim());
        button.textContent = button.dataset.done;
        setTimeout(() => { button.textContent = before; }, 2500);
      } catch {
        getSelection().selectAllChildren(code);
      }
    });
  }

  // the menu of the phone for sharing, or the link on the clipboard where there is none
  const share = document.querySelector(".share"), name = share.textContent;
  share.hidden = false;
  share.addEventListener("click", async () => {
    const url = document.querySelector("link[rel=canonical]").href;
    try {
      if (navigator.share) return await navigator.share({ title: document.title, text: document.querySelector("h1").textContent, url });
      await navigator.clipboard.writeText(url);
      share.textContent = share.dataset.done;
      setTimeout(() => { share.textContent = name; }, 2500);
    } catch {}   // the visitor closed the menu again
  });
}
