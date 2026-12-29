// Player photos from Wikimedia Commons, looked up when a page or card renders. Nothing is
// stored: the browser asks Wikidata which photo goes with a player, asks Commons for that
// file's licence and credit, and loads the image straight from Wikimedia.
//
// Only photos that can be reused under the cards' own licence come back: public domain, CC0,
// and CC BY without share-alike. A CC BY-SA photo, once cropped into a card, would make the
// whole card BY-SA, which the data's CC BY-NC-SA licence can't be relicensed as.
//
//   const [p] = await portraits("Jannik Sinner");          // Wikidata's main photo, if free
//   const all = await portraits("Stefan Edberg", { max: 20 }); // plus dated photos from the
//                                                          // player's Commons category
//
// Each result: { file, page, url, thumb, width, height, artist, credit, licence, licenceUrl,
// date, year, source }. `credit` is the line a card prints; `source` is "wikidata" for the
// player's main photo and "category" for the rest. Failures (offline, rate limited, no photo)
// resolve to [] so a caller can always draw without one.

const WIKIDATA = "https://www.wikidata.org/w/api.php";
const COMMONS = "https://commons.wikimedia.org/w/api.php";
const TENNIS = "Q847";                 // sport: tennis
const TENNIS_PLAYER = "Q10833314";     // occupation: tennis player

async function api(base, params) {
  const q = new URLSearchParams({ ...params, format: "json", origin: "*" });
  const res = await fetch(`${base}?${q}`);
  if (!res.ok) throw new Error(`${new URL(base).host}: HTTP ${res.status}`);
  return res.json();
}

const ids = (claims, p) => (claims[p] || [])
  .map((c) => c.mainsnak && c.mainsnak.datavalue && c.mainsnak.datavalue.value)
  .map((v) => (v && typeof v === "object" ? v.id : v)).filter(Boolean);

// Preferred-rank statements first, deprecated ones never.
const ranked = (claims, p) => (claims[p] || [])
  .filter((c) => c.rank !== "deprecated")
  .sort((a, b) => (b.rank === "preferred") - (a.rank === "preferred"))
  .map((c) => c.mainsnak && c.mainsnak.datavalue && c.mainsnak.datavalue.value)
  .filter(Boolean);

// The player's Wikidata item: the first search hit that plays tennis.
async function playerItem(name) {
  const s = await api(WIKIDATA, {
    action: "wbsearchentities", search: name, language: "en", type: "item", limit: "7",
  });
  const hits = (s.search || []).map((x) => x.id);
  if (!hits.length) return null;
  const e = await api(WIKIDATA, {
    action: "wbgetentities", ids: hits.join("|"), props: "claims",
  });
  for (const id of hits) {
    const claims = (e.entities && e.entities[id] && e.entities[id].claims) || {};
    if (ids(claims, "P641").includes(TENNIS) || ids(claims, "P106").includes(TENNIS_PLAYER)) {
      return {
        id, images: ranked(claims, "P18"), category: ranked(claims, "P373")[0] || null,
      };
    }
  }
  return null;
}

const strip = (html) => {
  const d = document.createElement("div");
  d.innerHTML = String(html || "");
  return d.textContent.replace(/\s+/g, " ").trim();
};

// Free to reuse with credit and without share-alike.
export function reusable(code) {
  const c = String(code || "").toLowerCase();
  if (!c || c.includes("-sa") || c.includes("nc") || c.includes("nd")) return false;
  return c === "cc0" || c.startsWith("pd") || /^cc-by-\d/.test(c);
}

// Share-alike photos, for a page that shows them unaltered beside their credit. A card that
// crops or composites a photo must not use these (see reusable()).
export function shareAlikeOk(code) {
  return /^cc-by-sa-\d/.test(String(code || "").toLowerCase());
}

function yearOf(s) {
  const m = String(s || "").match(/\b(18|19|20)\d{2}\b/);
  return m ? Number(m[0]) : null;
}

// Licence and credit for up to 50 files at once, in the order given.
async function fileInfo(files, width) {
  if (!files.length) return [];
  const titles = files.map((f) => (f.startsWith("File:") ? f : `File:${f}`));
  const r = await api(COMMONS, {
    action: "query", titles: titles.join("|"), prop: "imageinfo",
    iiprop: "url|size|extmetadata", iiurlwidth: String(width),
    iiextmetadatafilter: "License|LicenseShortName|LicenseUrl|Artist|Credit|DateTimeOriginal|DateTime",
  });
  // The API normalises titles (underscores, first letter), so map back through that.
  const norm = new Map(((r.query && r.query.normalized) || []).map((n) => [n.from, n.to]));
  const byTitle = new Map(Object.values((r.query && r.query.pages) || {}).map((p) => [p.title, p]));
  return titles.map((t) => {
    const p = byTitle.get(norm.get(t) || t);
    const ii = p && p.imageinfo && p.imageinfo[0];
    if (!ii) return null;
    const m = ii.extmetadata || {};
    const v = (k) => (m[k] ? m[k].value : "");
    const artist = strip(v("Artist")) || strip(v("Credit")) || "unknown author";
    const licence = strip(v("LicenseShortName")) || v("License");
    const date = strip(v("DateTimeOriginal")) || "";
    return {
      file: p.title, page: ii.descriptionurl, url: ii.url, thumb: ii.thumburl || ii.url,
      width: ii.width, height: ii.height, artist, licence, licenceUrl: v("LicenseUrl"),
      licenceCode: v("License"), date, year: yearOf(date),
      credit: `${artist}, ${licence}`,
    };
  }).filter(Boolean);
}

async function categoryFiles(category, limit) {
  const r = await api(COMMONS, {
    action: "query", list: "categorymembers", cmtitle: `Category:${category}`,
    cmtype: "file", cmlimit: String(Math.min(limit, 50)),
  });
  return ((r.query && r.query.categorymembers) || []).map((x) => x.title)
    .filter((t) => /\.(jpe?g|png|webp)$/i.test(t));
}

// Cached per name and options, as the promise, and dropped on failure so a retry can work.
const cache = new Map();

export function portraits(name, { max = 1, width = 480, file = null, shareAlike = false } = {}) {
  const key = JSON.stringify([name, max, width, file, shareAlike]);
  if (!cache.has(key)) {
    cache.set(key, lookup(name, max, width, file, shareAlike).catch((e) => {
      cache.delete(key);
      console.warn(`portrait for ${name}: ${e.message}`);
      return [];
    }));
  }
  return cache.get(key);
}

async function lookup(name, max, width, file, shareAlike = false) {
  // A file named by hand skips Wikidata, for when its main photo isn't reusable. With
  // shareAlike, a CC BY-SA file is allowed too, flagged so the caller shows it uncropped.
  if (file) {
    return (await fileInfo([file], width))
      .filter((x) => reusable(x.licenceCode) || (shareAlike && shareAlikeOk(x.licenceCode)))
      .map((x) => ({ ...x, source: "manual", shareAlike: shareAlikeOk(x.licenceCode) }));
  }
  const item = await playerItem(name);
  if (!item) return [];
  const main = (await fileInfo(item.images.slice(0, 5), width))
    .filter((x) => reusable(x.licenceCode)).map((x) => ({ ...x, source: "wikidata" }));
  if (main.length >= max || !item.category) return main.slice(0, max);
  const seen = new Set(main.map((x) => x.file));
  const more = (await categoryFiles(item.category, 50)).filter((t) => !seen.has(t));
  const extra = (await fileInfo(more, width))
    .filter((x) => reusable(x.licenceCode)).map((x) => ({ ...x, source: "category" }))
    .sort((a, b) => (a.year || 9999) - (b.year || 9999));
  return main.concat(extra).slice(0, max);
}

// Resolves once an image has loaded (true) or failed or timed out (false).
export function loaded(img, ms = 15000) {
  if (img.complete && img.naturalWidth) return Promise.resolve(true);
  return new Promise((done) => {
    const t = setTimeout(() => done(false), ms);
    img.addEventListener("load", () => { clearTimeout(t); done(true); }, { once: true });
    img.addEventListener("error", () => { clearTimeout(t); done(false); }, { once: true });
  });
}
