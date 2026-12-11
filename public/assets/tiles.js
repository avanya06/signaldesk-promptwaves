/* Mosaic tile generator. One source of truth: every tile is drawn cell-by-cell (tesserae) on a canvas,
   then reused as DOM background images AND as WebGL textures in the 3D hero. */
(function () {
  const C = {Y: "#FFC833", O: "#D46500", C: "#EBE8DC", N: "#33334A", B: "#5B6FD0", S: "#8DB8EA", W: "#F7F3E6", D: "#F2A900"};
  const N = 22; // tesserae per side

  // colour of a single tessera for each pattern; x,y in [-1,1]
  const PAT = {
    diamond(x, y) {
      const e = Math.max(Math.abs(x), Math.abs(y)); if (e > .86) return e > .93 ? C.N : C.O;
      const d = Math.abs(x) + Math.abs(y);
      if (d < .2) return C.W; if (d < .42) return C.S; if (d < .62) return C.B; if (d < .76) return C.N; return (Math.abs(x * 7 | 0) + Math.abs(y * 7 | 0)) % 2 ? C.Y : C.D;
    },
    circle(x, y) {
      const e = Math.max(Math.abs(x), Math.abs(y)); if (e > .94) return C.N;
      const r = Math.hypot(x, y);
      if (r < .14) return C.W; if (r < .3) return C.S; if (r < .42) return C.B; if (r < .5) return C.S; if (r < .6) return C.W;
      if (r < .76) return C.O; if (r < .86) return C.N; return C.W;
    },
    butterfly(x, y) {
      const e = Math.max(Math.abs(x), Math.abs(y)); if (e > .93) return C.N;
      const ax = Math.abs(x), ay = Math.abs(y), u = (ax + ay - 1) * .7071, v = (ax - ay) * .7071; // along diagonal of each quadrant
      const qd = Math.hypot((ax - .5), (ay - .5)); // distance from quadrant centre
      const ell = (u + .0) ** 2 / .13 + (v) ** 2 / .036;
      const w = ((ax - .5) * .7071 + (ay - .5) * .7071) , z = ((ax - .5) * .7071 - (ay - .5) * .7071);
      const t = (w / .46) ** 2 + (z / .3) ** 2;
      if (t < .55) return t < .18 ? C.B : C.S; if (t < .85) return C.N;
      if (ax < .12 || ay < .12) return C.Y;
      return (ax > .8 && ay > .8) ? C.O : C.Y;
    },
    star(x, y) {
      const e = Math.max(Math.abs(x), Math.abs(y)); if (e > .94) return C.N; if (e > .86) return C.W;
      const r = Math.hypot(x, y), th = Math.atan2(y, x), R = .62 + .3 * Math.cos(4 * th) ** 8 * 1 + .1 * Math.cos(8 * th);
      const star = .46 + .26 * Math.abs(Math.cos(2 * th));
      if (r < .14) return C.W; if (r < .27) return C.Y; if (r < .36) return C.O;
      if (r < star - .08) return C.B; if (r < star) return C.N; return C.W;
    },
    starOrange(x, y) {
      const r = Math.hypot(x, y), th = Math.atan2(y, x), star = .5 + .34 * Math.abs(Math.cos(2 * th)) ** 3;
      if (r < .16) return C.W; if (r < .26) return C.Y; if (r < .36) return C.O; if (r < .44) return C.N;
      if (r < star - .1) return C.B; if (r < star) return C.N; return C.O;
    },
  };

  const cache = {};
  function draw(type, px = 256) {
    const key = type + px; if (cache[key]) return cache[key];
    const cv = document.createElement("canvas"); cv.width = cv.height = px; const g = cv.getContext("2d"), s = px / N, f = PAT[type];
    g.fillStyle = "#EFD684"; g.fillRect(0, 0, px, px);
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
      const x = (i + .5) / N * 2 - 1, y = (j + .5) / N * 2 - 1; g.fillStyle = f(x, y);
      const r = s * .18, pad = s * .07, X = i * s + pad, Y = j * s + pad, w = s - pad * 2;
      g.beginPath(); g.roundRect ? g.roundRect(X, Y, w, w, r) : g.rect(X, Y, w, w); g.fill();
    }
    return (cache[key] = cv);
  }
  const url = (t, px) => draw(t, px || 160).toDataURL();

  const TYPES = ["starOrange", "butterfly", "diamond", "circle", "star"];
  window.Tiles = {draw, url, TYPES, C};

  const st = document.createElement("style"); st.textContent = TYPES.map(k => `.t-${k}{background-image:url(${url(k)})}`).join("\n"); document.head.appendChild(st);
  const tile = t => { const d = document.createElement("i"); d.className = "tile t-" + t; return d; };
  window.Tiles.el = tile;

  // decorate: corner clusters in each section, logo, footer, bullets
  function decorate() {
    document.querySelectorAll("section.wrap").forEach((sec, k) => {
      const tl = document.createElement("div"); tl.className = "tiles tl";
      (k % 2 ? ["starOrange", "butterfly", "circle"] : ["starOrange", "butterfly"]).forEach(t => tl.appendChild(tile(t)));
      const br = document.createElement("div"); br.className = "tiles br"; ["diamond", "starOrange"].forEach(t => br.appendChild(tile(t)));
      sec.append(tl, br);
    });
    const wall = document.querySelector(".wall"); if (wall) ["diamond","butterfly","circle","starOrange","circle","diamond","butterfly","star","starOrange"].forEach(k => wall.appendChild(tile(k)));
    const logo = document.querySelector(".logo"); if (logo) { logo.textContent = ""; const im = document.createElement("img"); im.src = "assets/logo.svg"; im.alt = ""; im.width = im.height = 38; logo.appendChild(im); }
    const ft = document.querySelector(".foot-tiles"); if (ft) TYPES.concat(TYPES).forEach(t => ft.appendChild(tile(t)));
    document.querySelectorAll(".pipe li b").forEach((b, i) => { const t = tile(TYPES[i % 5]); t.classList.add("mini"); b.before(t); });
  }
  if (document.readyState !== "loading") decorate(); else document.addEventListener("DOMContentLoaded", decorate);
})();
