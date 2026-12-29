"""Build ``eras.json``, the data behind the site's player eras page (``docs/eras.html``).

The ``player_eras`` table splits a long career in two when its early-vs-late style gap
clears 1.5x the noise from random halves of the same points. Three more things decide what
the page can say about a split, and this computes them:

* **Stability.** The career's matches are resampled with replacement and the test re-run.
  A split that clears the bar in most resamples is a finding; one that clears it in a few
  is a coin toss near the threshold. Splits holding in 80%+ of resamples are shown as
  clear, 50-80% as likely, and the rest are left off.
* **Tour drift.** The whole tour, and the way matches were charted, changed over the same
  years. Each change is shown beside the tour's own change, and the size of a change is
  measured after taking the tour's out.
* **Scale.** How far a player moved, net of the tour's drift and of sampling noise, as a
  share of the median distance between two different players.

Aggregates only, a few kB. Run: ``match-charting-project site build-eras`` (needs
tennis.duckdb).
"""

import json
import zlib
from collections import defaultdict
from datetime import date

import numpy as np

from match_charting_project.analysis import career_eras as ce
from match_charting_project.paths import DATA_DIR, DB_PATH

OUT = DATA_DIR / "eras.json"
BOOT = 200            # match resamples per candidate
BOOT_R = 100          # random-split repeats inside each resample (the full test uses ce.R)
STABLE = 0.8          # share of resamples that must clear the bar for a card
SHOW_MIN = 0.5         # below this the split is a coin toss, and is left off the page
YEAR_MIN = 300        # a season needs this many points to be drawn as a dot

# Plain names, the unit each is shown in, and the phrase for a rise and a fall.
FEATURES = {
    "serve_wide": ("First serves out wide", "pct", "more serves out wide", "fewer serves out wide"),
    "serve_t": ("First serves down the T", "pct", "more serves down the T", "fewer serves down the T"),
    "ace_rate": ("Aces per service point", "pct", "more aces", "fewer aces"),
    "df_rate": ("Double faults per service point", "pct", "more double faults", "fewer double faults"),
    "slice_pct": ("Rally shots sliced", "pct", "more slice", "less slice"),
    "net_pct": ("Rally shots at the net", "pct", "more net play", "less net play"),
    "fh_share": ("Groundstrokes hit as forehands", "pct", "more forehands", "more backhands"),
    "avg_rally_len": ("Shots per point", "num", "longer points", "shorter points"),
    "gs_winner_rate": ("Groundstroke winners per point", "pct", "more groundstroke winners",
                       "fewer groundstroke winners"),
    "unforced_rate": ("Unforced errors per point", "pct", "more unforced errors",
                      "fewer unforced errors"),
}
assert list(FEATURES) == ce.FEATURES


def _between_player(eligible: dict, mu, sd) -> float:
    """Median style distance between two different players' whole careers (as run.py)."""
    rng = np.random.default_rng(0)
    means = {n: ce.wz(P, P["years"], mu, sd) for n, P in eligible.items()}
    names = list(means)
    d = [np.linalg.norm(means[a] - means[b])
         for a, b in (rng.choice(names, 2, replace=False) for _ in range(2000))]
    return float(np.median(d))


def _raw(P: dict, years) -> np.ndarray:
    """Points-weighted raw feature values over a subset of a player's years."""
    w = np.array([P["cnt"][y] for y in years], float)
    return sum(w[i] * P["vec"][y] for i, y in enumerate(years)) / w.sum()


def _stability(matches: dict, year_of: dict, mu, sd, seed: int) -> float:
    """Share of match resamples in which the split still clears ce.NOISE_RATIO."""
    rng = np.random.default_rng(seed)
    mids = sorted(matches)   # DuckDB returns rows in no fixed order
    saved, ce.R = ce.R, BOOT_R
    try:
        hits = runs = 0
        for _ in range(BOOT):
            Q = ce.fingerprint(matches, year_of, rng.choice(mids, len(mids), replace=True))
            c = ce.chrono_gap(Q, mu, sd)
            r = ce.random_gap(Q, mu, sd, seed=int(rng.integers(1 << 31)))
            if c is None or r is None:
                continue
            runs += 1
            hits += c / r > ce.NOISE_RATIO
    finally:
        ce.R = saved
    return hits / runs if runs else 0.0


def _summary(z_adj: np.ndarray, k: int = 2) -> str:
    """'Fewer double faults, more aces': the biggest tour-adjusted shifts, as words."""
    order = [i for i in np.argsort(-np.abs(z_adj)) if abs(z_adj[i]) >= 0.4][:k]
    words = [FEATURES[ce.FEATURES[i]][2 if z_adj[i] > 0 else 3] for i in order]
    s = ", ".join(words) or "a broad, small shift"
    return s[0].upper() + s[1:]


def compute(con) -> dict:
    out = {"generated": date.today().isoformat(), "noise_ratio": ce.NOISE_RATIO,
           "stable_share": STABLE, "resamples": BOOT,
           "features": [{"key": k, "label": v[0], "unit": v[1]} for k, v in FEATURES.items()],
           "between_player": {}, "players": []}
    for gender in ("M", "W"):
        acc, year_of = ce.match_counts(con, gender)
        fp = {n: ce.fingerprint(m, year_of) for n, m in acc.items()}
        mu, sd = ce.standardizer(fp)
        eligible = {n: P for n, P in fp.items() if P["total"] >= ce.MIN_ERA}
        bp = _between_player(eligible, mu, sd)
        out["between_player"][gender] = round(bp, 3)

        # The tour, season by season: pooled raw rates, and the points-weighted z mean.
        pooled: dict = defaultdict(lambda: defaultdict(float))
        tz: dict = defaultdict(lambda: [np.zeros(len(mu)), 0.0])
        for n, m in acc.items():
            for mid, c in m.items():
                for k, v in c.items():
                    pooled[year_of[mid]][k] += v
        for P in fp.values():
            for y in P["years"]:
                tz[y][0] += P["cnt"][y] * (P["vec"][y] - mu) / sd
                tz[y][1] += P["cnt"][y]
        tour_raw = {y: ce._vec(c) for y, c in pooled.items()}
        tour_z = {y: v[0] / v[1] for y, v in tz.items()}

        res = ce.evaluate(con, gender)
        for name, gap, noise, ratio, P in res["rows"]:
            if ratio <= ce.NOISE_RATIO:
                continue
            stab = _stability(acc[name], year_of, mu, sd, zlib.crc32(name.encode()) & 0xFFFFFFFF)
            if stab < SHOW_MIN:
                continue
            a, b = ce.greedy_k(P, 2)
            w = {y: P["cnt"][y] for y in P["years"]}

            def tour_over(ys, table, w=w):
                return sum(w[y] * table[y] for y in ys) / sum(w[y] for y in ys)

            z = ce.wz(P, b, mu, sd) - ce.wz(P, a, mu, sd)
            z_tour = tour_over(b, tour_z) - tour_over(a, tour_z)
            z_adj = z - z_tour
            # The gap between any two halves includes sampling noise, which is largest for a
            # thinly charted career; take the random-halves gap out in quadrature so thin
            # careers don't look like bigger changes than they were.
            adj_gap = float(np.linalg.norm(z_adj))
            moved = float(np.sqrt(max(adj_gap ** 2 - noise ** 2, 0.0)))
            order = [ce.FEATURES[i] for i in np.argsort(-np.abs(z_adj))]
            ta, tb = tour_over(a, tour_raw), tour_over(b, tour_raw)
            ra, rb = _raw(P, a), _raw(P, b)
            seasons = [y for y in P["years"] if P["cnt"][y] >= YEAR_MIN]
            out["players"].append({
                "name": name, "gender": gender,
                "stability": round(stab, 2), "stable": stab >= STABLE,
                "ratio": round(ratio, 2), "gap": round(gap, 3), "adj_gap": round(adj_gap, 3),
                "share_of_player": round(moved / bp, 3),
                "summary": _summary(z_adj),
                "eras": [{"y0": min(e), "y1": max(e), "points": ce.era_points(P, e),
                          "matches": sum(1 for mid in acc[name] if year_of[mid] in set(e))}
                         for e in (a, b)],
                "order": order,
                "shift": {f: {"early": round(float(ra[i]), 4), "late": round(float(rb[i]), 4),
                              "tour_early": round(float(ta[i]), 4),
                              "tour_late": round(float(tb[i]), 4),
                              "z": round(float(z[i]), 2), "z_adj": round(float(z_adj[i]), 2)}
                          for i, f in enumerate(ce.FEATURES)},
                "seasons": [{"y": y, "points": P["cnt"][y],
                             "v": [round(float(x), 4) for x in P["vec"][y]],
                             "tour": [round(float(x), 4) for x in tour_raw[y]]}
                            for y in seasons],
                "cut": max(a),
            })
    out["players"].sort(key=lambda p: (not p["stable"], -p["share_of_player"]))
    return out


def build_eras() -> int:
    """Write ``data/eras.json``. Returns the number of careers with a card."""
    import duckdb

    if not DB_PATH.exists():
        raise FileNotFoundError(f"No database at {DB_PATH}. Run: match-charting-project ingest")
    con = duckdb.connect(str(DB_PATH), read_only=True)
    data = compute(con)
    con.close()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False))
    return sum(p["stable"] for p in data["players"])
