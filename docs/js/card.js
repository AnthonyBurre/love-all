// The share card (card.html): a player or a matchup as one 4:5 image.
//
// Nothing here computes a figure. The matchup panel renders off-screen exactly as the site
// shows it, and the card lifts its sections into a fixed frame, so a card always says what
// the panel says.
import { openMatchup } from "./matchup.js";
import { query } from "./db.js";
import { flagEmoji } from "./flags.js";

const P = new URLSearchParams(location.search);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// Where the card says to go. The Pages URL until the site has a domain of its own.
const SITE = "anthonyburre.github.io/love-all";

// The Match Charting Project is CC BY-NC-SA 4.0: credit, non-commercial, share-alike. The
// card is an adaptation of it, so it carries the credit and goes out under the same licence.
const CREDIT = `Data: Match Charting Project by Jeff Sackmann / Tennis Abstract,
  CC BY-NC-SA 4.0. This image is CC BY-NC-SA 4.0 too.`;

const side = (name, country) => {
  const parts = String(name || "").trim().split(/\s+/);
  return {
    name, matched: name, country: country || "",
    short: parts.length > 1 ? `${parts[0][0]}. ${parts.slice(1).join(" ")}` : name,
    sets: [], set_wins: [],
  };
};

const surname = (n) => String(n || "").trim().split(/\s+/).slice(1).join(" ") || n;

// Resolves once the panel has replaced its loading slot.
function panelReady() {
  return new Promise((done) => {
    const body = document.getElementById("matchupBody");
    const ok = () => {
      const slot = body.querySelector("#cardslot");
      return slot && !slot.classList.contains("loading");
    };
    if (ok()) return done();
    const mo = new MutationObserver(() => { if (ok()) { mo.disconnect(); done(); } });
    mo.observe(body, { childList: true, subtree: true, attributes: true });
  });
}

// A panel section by its heading.
function sectionByTitle(root, title) {
  return [...root.querySelectorAll("section.msec")]
    .find((s) => s.querySelector(".sechead")?.textContent.trim().toLowerCase().startsWith(title));
}

const clone = (el) => (el ? el.cloneNode(true) : null);

function nameBlock(s, tag) {
  const flag = flagEmoji(s.country);
  return `<div class="scname ${tag}">
    <span class="scbar"></span>
    <span class="scfirst">${flag ? `<span class="scflag">${flag}</span>` : ""}${esc(
    String(s.name).split(/\s+/)[0])}</span>
    <span class="sclast">${esc(surname(s.name))}</span>
  </div>`;
}

function frame(kind, head, body) {
  const ev = P.get("ev");
  return `
    <header class="schead">
      <p class="scbrand">Love All<span class="sckind">${esc(kind)}</span>${
    ev ? `<span class="scev">${esc(ev)}</span>` : ""}</p>
      ${head}
    </header>
    <div class="scbody">${body}</div>
    <footer class="scfoot">
      <p class="scurl">${esc(SITE)}</p>
      <p class="sccredit">${CREDIT}</p>
    </footer>`;
}

async function meetings(a, b, g) {
  try {
    const r = await query(
      `SELECT count(*) AS n, min(year) AS y0 FROM charted_matches WHERE gender = ?
       AND ((p1_norm = lower(?) AND p2_norm = lower(?)) OR (p1_norm = lower(?) AND p2_norm = lower(?)))`,
      [g, a, b, b, a]);
    return r.length ? { n: Number(r[0].n), y0: r[0].y0 } : null;
  } catch (e) { return null; }
}

async function main() {
  const card = document.getElementById("card");
  const g = P.get("g") === "W" ? "W" : "M";
  const A = side(P.get("a"), P.get("ca"));
  const B = P.get("b") ? side(P.get("b"), P.get("cb")) : side("TBD");
  const solo = B.name === "TBD";
  const theme = P.get("theme") || "aus-hard";
  if (theme !== "grass") document.body.dataset.theme = theme;

  const m = { id: "card", state: "pre", a: A, b: B, charted: false, chart_id: null };
  const t = {
    id: "card", name: P.get("ev") || "Love All", gender: g, event: {}, year: "",
    rounds: [{ rank: 1, label: "", matches: [m] }],
  };
  const ready = panelReady();
  await openMatchup(m, t);
  await ready;
  const body = document.getElementById("matchupBody");

  if (solo) {
    card.classList.add("solo");
    const head = `<div class="scnames">${nameBlock(A, "a")}</div>`;
    const [ps] = await query(
      "SELECT hold_rate, break_rate FROM player_summary WHERE player = ? AND gender = ?",
      [A.name, g]);
    const pc = (x) => (x == null ? "—" : `${(Number(x) * 100).toFixed(1)}%`);
    const sig = [["serve + 1", "Serve + 1"], ["court patterns", "Rally pattern"]]
      .map(([t, label]) => {
        const c = sectionByTitle(body, t)?.querySelector('[data-side="a"] .pcard2');
        return c ? [label, clone(c)] : null;
      }).filter(Boolean);
    card.innerHTML = frame("Player profile", head, `
      <div class="scgrid">
        <div class="sccol">
          <div class="scstats">
            <div class="scstat"><b>${pc(ps && ps.hold_rate)}</b><span>service games held</span></div>
            <div class="scstat"><b>${pc(ps && ps.break_rate)}</b><span>return games broken</span></div>
          </div>
          <div class="scrows"></div>
          <p class="scnote">Dot: ${esc(surname(A.name))}. Shaded: the middle half of the
            charted tour.</p>
          <p class="scsub">First serve direction</p>
          <div class="scserve"></div>
        </div>
        <div class="sccol">
          <p class="scsub">Charted points by season</p>
          <div class="scband"></div>
          <p class="scsub">Signature patterns <span>vs the tour</span></p>
          <div class="scsig"></div>
        </div>
      </div>`);
    const put = (sel, el) => { if (el) card.querySelector(sel).append(clone(el)); };
    put(".scband", body.querySelector(".pband"));
    put(".scrows", body.querySelector(".tape .pbtops"));
    put(".scrows", body.querySelector(".tape .pbcmp"));
    for (const [label, c] of sig) {
      const w = document.createElement("div");
      w.className = "scsigcell";
      w.innerHTML = `<p class="scsiglab">${esc(label)}</p>`;
      w.append(c);
      card.querySelector(".scsig").append(w);
    }
    const sv = sectionByTitle(body, "serve direction")?.querySelector('[data-side="a"]');
    if (sv) {
      const c = clone(sv);
      c.querySelector(".colwho")?.remove();
      card.querySelector(".scserve").append(c);
    }
  } else {
    const met = await meetings(A.name, B.name, g);
    const head = `<div class="scnames">${nameBlock(A, "a")}<span class="scvs">vs</span>${nameBlock(B, "b")}</div>`;
    const gs = sectionByTitle(body, "the groundstrokes");
    card.innerHTML = frame("Matchup profile", head, `
      <div class="sctop">
        <div class="scband"><p class="scsub">Charted points by season</p></div>
        <div class="scring"><p class="scsub">Holds and breaks</p></div>
      </div>
      <div class="scrows"></div>
      <p class="scsub">Groundstrokes <span>winners up, unforced errors down, width = share</span></p>
      <div class="scgs"></div>
      ${met && met.n ? `<p class="scmet">${met.n === 1
        ? `<b>One</b> of their meetings since ${esc(met.y0)} is`
        : `<b>${met.n}</b> of their meetings since ${esc(met.y0)} are`} charted point by
        point.</p>` : ""}`);
    const put = (sel, el) => { if (el) card.querySelector(sel).append(clone(el)); };
    put(".scband", body.querySelector(".pband"));
    put(".scring", body.querySelector(".tape .dnstack"));
    put(".scrows", body.querySelector(".tape .pbtops"));
    put(".scrows", body.querySelector(".tape .pbcmp"));
    put(".scgs", gs && gs.querySelector(".gsblock"));
  }
  // Notes and keys explain the panel; on an image they are clutter.
  for (const el of card.querySelectorAll(".figkey, .tapenote, details")) el.remove();
  // A long archetype or a fifth figure row can push the frame. The groundstroke plot is the
  // one drawing whose height is free, so it gives the room back, down to a floor.
  // The season pyramid gets a fixed height whatever the span of seasons, so a long career
  // doesn't push the frame.
  const seasons = card.querySelectorAll(".covrow").length;
  if (seasons) {
    const row = Math.max(4, Math.min(9, 96 / seasons));
    card.style.setProperty("--card-covrow", `${row.toFixed(2)}px`);
    card.style.setProperty("--card-covbar", `${(row * 0.66).toFixed(2)}px`);
  }
  card.removeAttribute("aria-busy");
  document.documentElement.dataset.cardReady = "1";
}

main().catch((e) => {
  console.error(e);
  document.documentElement.dataset.cardReady = "error";
});
