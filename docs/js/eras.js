// The player eras page: one card per career that changed, read from data/eras.json (built by
// `match-charting-project site build-eras`). No database here; the file is a few hundred kB of
// aggregates, so it loads whole.

import { portraits, loaded } from "./portraits.js";

const NS = "http://www.w3.org/2000/svg";
const SHOWN = 3;         // measures drawn per card; the rest are in the table

// Measures with a better end: more aces and winners, fewer double faults and errors. The
// rest (where the serve goes, slice, net play, forehand share, point length) are style
// choices with no better end, so they stay neutral.
const GOOD = { ace_rate: 1, df_rate: -1, gs_winner_rate: 1, unforced_rate: -1 };
const NEAR_ZERO = 0.2;   // a net shift under this many SDs is called no change

// "better", "worse" or "style", judged on the change net of the tour's.
function verdict(key, sh) {
  const dir = GOOD[key];
  if (!dir) return "style";
  if (Math.abs(sh.z_adj) < NEAR_ZERO) return "flat";
  return dir * sh.z_adj > 0 ? "better" : "worse";
}
const VERDICT_WORD = { better: "better", worse: "worse", flat: "no real change", style: "style" };
let DATA = null;
let gender = "all";

// The charting data spells "Mcenroe"; restore the capital after Mc.
const display = (n) => n.replace(/\bMc([a-z])/g, (_, c) => "Mc" + c.toUpperCase());

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

function svg(tag, attrs = {}) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  return e;
}

function fmt(v, unit) {
  return unit === "pct" ? `${(v * 100).toFixed(1)}%` : v.toFixed(2);
}

// Change in the measure's own unit: percentage points for rates, shots for point length.
function fmtDelta(d, unit) {
  const s = d > 0 ? "+" : d < 0 ? "−" : "±";
  const a = Math.abs(d);
  return unit === "pct" ? `${s}${(a * 100).toFixed(1)} pts` : `${s}${a.toFixed(2)}`;
}

const tip = document.getElementById("tip");
function showTip(evt, lines) {
  tip.replaceChildren(...lines.map((l, i) => el("div", i ? "tl" : "th", l)));
  tip.hidden = false;
  const pad = 12;
  const r = tip.getBoundingClientRect();
  let x = evt.clientX + pad;
  let y = evt.clientY + pad;
  if (x + r.width > innerWidth - 8) x = evt.clientX - r.width - pad;
  if (y + r.height > innerHeight - 8) y = evt.clientY - r.height - pad;
  tip.style.left = `${x}px`;
  tip.style.top = `${y}px`;
}
const hideTip = () => { tip.hidden = true; };

// One measure across the player's seasons: their dots, the tour's line, each era's average
// as a short rule, and the cut between the eras.
function chart(p, fi, feat) {
  const W = 300, H = 74, L = 4, R = 4, T = 8, B = 16;
  const ss = p.seasons;
  const y0 = ss[0].y, y1 = ss[ss.length - 1].y;
  const xs = (y) => L + (y1 === y0 ? 0.5 : (y - y0) / (y1 - y0)) * (W - L - R);
  const sh = p.shift[feat.key];
  const vals = ss.flatMap((s) => [s.v[fi], s.tour[fi]]).concat([sh.early, sh.late]);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const padv = (hi - lo) * 0.12 || 0.01;
  lo -= padv; hi += padv;
  const ys = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);

  const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "erachart", role: "img",
    "aria-label": `${feat.label}, by season, ${display(p.name)} against the tour` });

  // the cut, halfway between the early era's last season and the late era's first
  const late0 = ss.find((x) => x.y > p.cut);
  const cx = late0 ? (xs(p.cut) + xs(late0.y)) / 2 : xs(p.cut);
  s.append(svg("line", { x1: cx, x2: cx, y1: T - 4, y2: H - B + 2, class: "cut" }));

  // the tour
  s.append(svg("polyline", { class: "tour",
    points: ss.map((x) => `${xs(x.y).toFixed(1)},${ys(x.tour[fi]).toFixed(1)}`).join(" ") }));

  // each era's average, across its own span
  const early = ss.filter((x) => x.y <= p.cut), late = ss.filter((x) => x.y > p.cut);
  const rule = (v, xa, xb) =>
    s.append(svg("line", { x1: xa, x2: xb, y1: ys(v), y2: ys(v), class: "eramean" }));
  if (early.length) rule(sh.early, xs(early[0].y) - 3, cx - 3);
  if (late.length) rule(sh.late, cx + 3, xs(late[late.length - 1].y) + 3);

  // the seasons, each with a hit target larger than the dot
  for (const x of ss) {
    const g = svg("g", { class: "season", tabindex: "0" });
    g.append(svg("circle", { cx: xs(x.y), cy: ys(x.v[fi]), r: 9, class: "hit" }));
    g.append(svg("circle", { cx: xs(x.y), cy: ys(x.v[fi]), r: 3.6, class: "dot" }));
    const lines = [`${x.y}`, `${display(p.name)}: ${fmt(x.v[fi], feat.unit)}`,
      `Tour: ${fmt(x.tour[fi], feat.unit)}`, `${x.points.toLocaleString()} charted points`];
    g.addEventListener("pointermove", (e) => showTip(e, lines));
    g.addEventListener("pointerleave", hideTip);
    g.addEventListener("focus", () => {
      const r = g.getBoundingClientRect();
      showTip({ clientX: r.right, clientY: r.top }, lines);
    });
    g.addEventListener("blur", hideTip);
    s.append(g);
  }

  // The axis: the year the late era starts, at the cut and in bold, since it's the year the
  // card is about; then the end years, each dropped if it would run into the cut's label.
  const cutYear = p.eras[1].y0;
  s.append(Object.assign(svg("text", { x: cx, y: H - 3, "text-anchor": "middle", class: "ax axcut" }),
    { textContent: String(cutYear) }));
  for (const [yr, anchor] of [[y0, "start"], [y1, "end"]]) {
    if (Math.abs(xs(yr) - cx) < 44 || yr === cutYear) continue;
    s.append(Object.assign(svg("text", { x: xs(yr), y: H - 3, "text-anchor": anchor, class: "ax" }),
      { textContent: String(yr) }));
  }
  return s;
}

function measureRow(p, feat) {
  const fi = DATA.features.indexOf(feat);
  const sh = p.shift[feat.key];
  const vd = verdict(feat.key, sh);
  const row = el("div", `erarow v-${vd}`);
  const head = el("div", "erarowhead");
  const lab = el("span", "eralabel", feat.label);
  lab.append(" ", el("span", "eravd", VERDICT_WORD[vd]));
  head.append(lab);
  const v = el("span", "eravals");
  v.append(el("b", null, fmt(sh.early, feat.unit)), " → ", el("b", null, fmt(sh.late, feat.unit)));
  head.append(v);
  row.append(head);
  const tourD = sh.tour_late - sh.tour_early;
  row.append(el("div", "eratour",
    `${fmtDelta(sh.late - sh.early, feat.unit)} for them · tour ${fmtDelta(tourD, feat.unit)} over the same years`));
  row.append(chart(p, fi, feat));
  return row;
}

function table(p) {
  const d = el("details", "eraall");
  d.append(el("summary", null, "All ten measures"));
  const t = el("table");
  const hr = el("tr");
  for (const h of ["", `${p.eras[0].y0}–${p.eras[0].y1}`, `${p.eras[1].y0}–${p.eras[1].y1}`, "Tour change"])
    hr.append(el("th", null, h));
  const th = el("thead");
  th.append(hr);
  t.append(th);
  const tb = el("tbody");
  for (const key of p.order) {
    const f = DATA.features.find((x) => x.key === key);
    const sh = p.shift[key];
    const vd = verdict(key, sh);
    const tr = el("tr", `v-${vd}`);
    const name = el("td", null, f.label);
    if (vd === "better" || vd === "worse") name.append(" ", el("span", "eravd", vd));
    tr.append(name, el("td", null, fmt(sh.early, f.unit)),
      el("td", "late", fmt(sh.late, f.unit)),
      el("td", "muted", fmtDelta(sh.tour_late - sh.tour_early, f.unit)));
    tb.append(tr);
  }
  t.append(tb);
  d.append(t);
  return d;
}

// Photos for a card, chosen by hand from the player's Commons files: one from each era where
// a good one exists. Picking automatically by date wasn't good enough (wide court shots,
// an event poster, a blurry crop), so this lists file names only, checked by eye; the
// images and their credits are fetched from Wikimedia when the card shows. `year` stands in
// where the file carries no date. A player not listed gets no photo.
//
// Share-alike (CC BY-SA) files are allowed here because the page shows every photo whole,
// never cropped (see .eraphotos img), with its credit. The share cards can't use them.
const PHOTOS = {
  "Tim Henman": [{ file: "Tim Henman backhand volley Wimbledon 2004.jpg", year: 2004 }],
  "Andre Agassi": [{ file: "Agassi playing in argentina.jpg" }, { file: "Andre Agassi (2005).jpg" }],
  "Pete Sampras": [{ file: "Pete Sampras.jpg" }],
  "Alexander Zverev": [{ file: "Alexander Zverev (30004409818).jpg" }],
  "Novak Djokovic": [{ file: "Novak Djokovic (2017).jpg" },
    { file: "Novak Djokovic Paris 2024 Olympic Games (cropped).jpg" }],
  "Stefan Edberg": [{ file: "Stefan Edberg 2012-04-25 001.jpg" }],
  "Benoit Paire": [{ file: "Benoît Paire.png" }],
  "John Mcenroe": [{ file: "John McEnroe (1979).jpg" }],
  "Goran Ivanisevic": [{ file: "Goran Ivanisevic serve Wimbledon 2004 (cropped).jpg" }],
  "David Ferrer": [{ file: "David Ferrer - Roland-Garros 2013 - 014.jpg" },
    { file: "Ferrer US16 (21) (29749609722).jpg" }],
  "Venus Williams": [{ file: "Venus Williams (14948553428).jpg" }],
  "Karolina Pliskova": [{ file: "Karolína Plíšková (2023 DC Open) 03 (cropped).jpg" }],
  "Martina Hingis": [{ file: "Hingis RG16 (10) (27331857371).jpg" }],
  "Ivan Lendl": [{ file: "Lendl in Rotterdam (cropped).jpg" }],
  "Taylor Fritz": [{ file: "Fritz RG19 (23) (48199372707).jpg" },
    { file: "Taylor Fritz (2025 DC Open) 02.jpg" }],
  "Victoria Azarenka": [{ file: "Victoria Azarenka (41705054005).jpg" }],
  "Boris Becker": [{ file: "Boris Becker.jpg" }],
  "Andy Murray": [{ file: "2015 Australian Open - Andy Murray 12 (cropped).jpg" }],
  "Rafael Nadal": [{ file: "Rafael Nadal Roland Garros 2008.jpg" },
    { file: "Rafael Nadal en 2024 (cropped).jpg" }],
};

const safeUrl = (u) => (/^https:\/\//.test(u || "") ? u : null);

// Filled in once the card scrolls near the screen, so the page doesn't ask Wikimedia about
// all nineteen players at once. With no usable photo the strip just stays away.
async function addPhotos(c, p) {
  const listed = PHOTOS[p.name] || [];
  const found = await Promise.all(listed.map((x) =>
    portraits(p.name, { file: x.file, width: 360, shareAlike: true })
      .then(([r]) => r && { ...r, year: r.year || x.year || null })));
  const chosen = found.filter(Boolean);
  if (!chosen.length) return;
  const strip = el("div", `eraphotos n${chosen.length}`);
  const imgs = [];
  for (const x of chosen) {
    const src = safeUrl(x.thumb);
    if (!src) continue;
    const fig = el("figure");
    const img = el("img");
    img.alt = `${display(p.name)}${x.year ? `, ${x.year}` : ""}`;
    img.src = src;
    fig.append(img);
    if (x.year) fig.append(el("figcaption", null, String(x.year)));
    strip.append(fig);
    imgs.push([img, fig, x]);
  }
  const ok = await Promise.all(imgs.map(([img]) => loaded(img)));
  const shown = imgs.filter((_, i) => ok[i]);
  if (!shown.length) return;
  imgs.forEach(([, fig], i) => { if (!ok[i]) fig.remove(); });
  strip.className = `eraphotos n${shown.length}`;
  c.prepend(strip);
  // The licence credit every photo needs, linked to its Commons page.
  const cr = el("p", "eracredit");
  cr.append(shown.length > 1 ? "Photos: " : "Photo: ");
  shown.forEach(([, , x], i) => {
    if (i) cr.append("; ");
    const a = el("a", null, x.credit);
    const href = safeUrl(x.page);
    if (href) { a.href = href; a.target = "_blank"; a.rel = "noopener"; }
    cr.append(a);
  });
  c.append(cr);
}

const photoWatch = "IntersectionObserver" in window
  ? new IntersectionObserver((entries) => {
    for (const e of entries) {
      if (!e.isIntersecting) continue;
      photoWatch.unobserve(e.target);
      addPhotos(e.target, e.target._player);
    }
  }, { rootMargin: "400px 0px" })
  : null;

function card(p) {
  const c = el("article", `eracard ${p.stable ? "t-rich" : "t-some"}`);
  c._player = p;
  if (photoWatch) photoWatch.observe(c); else addPhotos(c, p);
  const top = el("header", "eratop");
  top.append(el("h3", "eraname", display(p.name)));
  const [a, b] = p.eras;
  top.append(el("p", "erayears", `${a.y0}–${a.y1}  →  ${b.y0}–${b.y1}`));
  c.append(top);
  c.append(el("p", "erasum", p.summary));

  const moved = el("div", "eramoved");
  const pct = Math.round(p.share_of_player * 100);
  const bar = el("div", "bar");
  const fill = el("div", "fill");
  fill.style.width = `${Math.min(pct, 100)}%`;
  bar.append(fill);
  moved.append(el("span", "lbl", `Moved ${pct}% of the way to a different player`), bar);
  c.append(moved);

  const sizes = el("p", "erasize",
    `${p.stable ? "Clear" : "Likely"}: holds in ${Math.round(p.stability * 100)}% of resamples · `
    + `${a.matches} + ${b.matches} charted matches`);
  c.append(sizes);

  const feats = p.order.slice(0, SHOWN).map((k) => DATA.features.find((f) => f.key === k));
  for (const f of feats) c.append(measureRow(p, f));
  c.append(table(p));
  return c;
}

function render() {
  const keep = (p) => gender === "all" || p.gender === gender;
  for (const [sec, grid, stable] of [["clear", "clearGrid", true], ["likely", "likelyGrid", false]]) {
    const list = DATA.players.filter((p) => p.stable === stable && keep(p));
    const g = document.getElementById(grid);
    g.replaceChildren(...list.map(card));
    const s = document.getElementById(sec);
    s.hidden = false;
    if (!list.length) {
      g.append(el("p", "eranone", stable && gender === "W"
        ? "No women's career clears this bar yet. Women's matches are charted more thinly, so the test has less to work with."
        : "None in this group."));
    }
  }
}

async function main() {
  const status = document.getElementById("status");
  try {
    const res = await fetch("./data/eras.json");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    DATA = await res.json();
  } catch (e) {
    status.textContent = "The eras data couldn't be loaded.";
    console.error("eras.json:", e);
    return;
  }
  status.remove();
  const n = DATA.players.length;
  document.getElementById("updated").textContent =
    `${n} careers · built ${DATA.generated} from the Match Charting Project`;
  for (const b of document.querySelectorAll("#genderTabs button")) {
    b.addEventListener("click", () => {
      gender = b.dataset.g;
      for (const o of document.querySelectorAll("#genderTabs button")) o.classList.toggle("on", o === b);
      render();
    });
  }
  render();
}

main();
