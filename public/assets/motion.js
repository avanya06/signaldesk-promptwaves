/* Light motion layer (no GSAP/Lenis, native scroll): 3D flip reveals, rotating tile-wall strips, stat count-up. */
(function () {
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];

  // 3D flip-in reveals
  const io = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } }), {rootMargin: "0px 0px -8% 0px", threshold: .05});
  function reveal(root) {
    $$(".pipe li, .fc, .card, .eyebrow, h2, .sub, .seg, .disclosure, .tab", root).forEach(el => {
      if (el.classList.contains("rv") || el.closest(".hero")) return;
      const sib = el.parentElement ? [...el.parentElement.children].indexOf(el) : 0;
      el.classList.add("rv"); el.style.transitionDelay = Math.min(sib, 8) * 60 + "ms"; io.observe(el);
    });
  }
  if (!reduce) {
    reveal(document);
    new MutationObserver(() => reveal(document.getElementById("forecasts"))).observe(document.getElementById("forecasts"), {childList: true});
  }

  // rotating 3D tile-wall strips between sections
  const strips = [];
  if (window.Tiles) $$("main > section.wrap").slice(1).forEach(sec => {
    const s = document.createElement("div"); s.className = "strip"; s.setAttribute("aria-hidden", "true");
    const n = Math.min(Math.ceil(innerWidth / 92) + 1, 16), cells = [];
    for (let i = 0; i < n; i++) {
      const c = document.createElement("div"); c.className = "cell";
      const a = document.createElement("i"), b = document.createElement("i"); a.className = "face t-" + Tiles.TYPES[i % 5]; b.className = "face b t-" + Tiles.TYPES[(i + 2) % 5];
      c.append(a, b); s.appendChild(c); cells.push(c);
    }
    sec.before(s); strips.push({s, cells});
  });
  // strips only animate while on screen (CSS animation toggled by IntersectionObserver, no scroll handler)
  const sio = new IntersectionObserver(es => es.forEach(e => e.target.classList.toggle("on", e.isIntersecting)), {threshold: 0});
  strips.forEach(({s, cells}) => { cells.forEach((c, i) => { c.style.animationDelay = (-i * .25) + "s"; }); sio.observe(s); });

  // hero stat count-up
  new MutationObserver(() => {
    $$("#heroStats dt:not(.cu)").forEach(dt => {
      dt.classList.add("cu"); const m = dt.textContent.match(/^([\d.]+)(%?)$/); if (!m || reduce) return;
      const end = parseFloat(m[1]), dec = (m[1].split(".")[1] || "").length, t0 = performance.now();
      (function step(t) { const k = Math.min((t - t0) / 1400, 1); dt.textContent = (end * (1 - Math.pow(1 - k, 3))).toFixed(dec) + m[2]; if (k < 1) requestAnimationFrame(step); })(t0);
    });
  }).observe(document.getElementById("heroStats"), {childList: true});
})();

/* 3D footer: mosaic cube faces, floating tiles, mouse parallax */
(function () {
  const foot = document.getElementById("siteFoot"); if (!foot || !window.Tiles) return;
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const T = window.Tiles.TYPES;
  foot.querySelectorAll(".cube .face").forEach((f, i) => { f.style.backgroundImage = `url(${window.Tiles.url(T[i % T.length], 200)})`; });
  const bars = foot.querySelectorAll(".signal-bars i"); bars.forEach((b, i) => { b.style.setProperty("--n", i); b.style.setProperty("--h", (46 + ((i * 37) % 40)) + "px"); });
  const fl = document.getElementById("footFloat");
  const spots = [[6, 18, 48, -60, -10], [14, 62, 38, 40, 12], [24, 30, 30, -20, 6], [76, 20, 52, -80, 14], [86, 58, 40, 60, -8], [66, 66, 30, 20, 10], [40, 12, 34, -40, -14], [52, 74, 36, 30, 8]];
  spots.forEach(([x, y, s, z, r], i) => { const e = window.Tiles.el(T[i % T.length]); e.style.cssText = `left:${x}%;top:${y}%;--s:${s}px;--z:${z}px;--r:${r}deg;--d:${6 + (i % 4)}s;--dl:${-i}s`; fl.appendChild(e); });
  if (reduce) return;
  const scene = foot.querySelector(".foot-scene");
  scene.addEventListener("pointermove", e => { const r = scene.getBoundingClientRect(), x = (e.clientX - r.left) / r.width - .5, y = (e.clientY - r.top) / r.height - .5; fl.style.transform = `rotateY(${x * 14}deg) rotateX(${-y * 10}deg)`; });
  scene.addEventListener("pointerleave", () => { fl.style.transform = ""; });
})();
