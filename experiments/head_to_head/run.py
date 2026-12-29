"""Head-to-head feasibility: does a rivalry say anything its two players' profiles don't?

A matchup panel already shows each player's charted profile. A head-to-head page is
only worth building if the meetings *between* two players carry signal beyond that:
if A serves wider, slices more, or wins fewer return points against B than A's own
profile and B's effect on everyone else together predict, consistently across their
meetings. This measures how often that is true, and how many meetings it takes.

  Step 1  coverage — unordered pairs with k+ charted meetings, by tour and era, and how
          many of those pairs are still active.
  Step 2  baseline — for every (match, player) side, the expectation without the
          rivalry: the player's own mean over a +-2-year window (matches against this
          opponent excluded, so the rivalry cannot leak into its own baseline), plus the
          opponent's effect on everyone else in the same window (again excluding this
          player), plus optionally a shrunk player-by-surface offset. The residual is
          the part a rivalry would have to explain.
  Step 3  is there a rivalry effect? The covariance of residuals between *different*
          meetings of the same directed pair estimates the variance of a true pair
          effect (tau^2), because match noise is independent across matches. The
          placebo is the same statistic for the same player's nearest-date matches
          against *other* opponents, which catches form drift and scheduling clusters
          that the window misses. The matchup ICC is (pair - placebo) / residual
          variance, and from it the meetings needed for the pair mean to be 50% / 70%
          signal (Spearman-Brown).
  Step 4  held out — chronologically, each meeting is predicted from the baseline alone
          and from the baseline plus the shrunk mean of the earlier meetings'
          residuals, with the ICC fit on the other half of pairs. Also scored: the raw
          "in their meetings" average a fan site would print, against the player's
          general profile.
  Step 5  active pairs that clear the bar, for the coming Australian Open.
  Step 6  one worked rivalry.

Writes reports/head_to_head.md, reports/head_to_head_pairs.csv, two figures.
"""

import math
import sys
import zlib
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from features import FEATURE_NAMES, LABEL, build_rows  # noqa: E402

from match_charting_project.analysis.coverage import connect  # noqa: E402
from match_charting_project.paths import PROJECT_ROOT  # noqa: E402

REPORTS = PROJECT_ROOT / "reports"
FIG = REPORTS / "figures"
CACHE = PROJECT_ROOT / "data" / "processed" / "head_to_head_rows.parquet"
RESULTS = PROJECT_ROOT / "data" / "processed" / "head_to_head_results.pkl"  # --report-only
GLABEL = {"M": "Men", "W": "Women"}

# Gates, reported next to the numbers they produce.
MIN_DEN = 20          # a feature's denominator in one match for that match to count
WINDOW_DAYS = 730     # +- window for the player's own baseline
MIN_WINDOW = 5        # matches (excluding the rival) the window needs
OPP_SHRINK = 5        # pseudo-matches pulling an opponent effect toward zero
SURF_SHRINK = 8       # pseudo-matches pulling a player-surface offset toward zero
BOOT = 300            # pair bootstrap draws
ACTIVE_SINCE = 2025   # a player charted in this year or later counts as active
SEED = 20261229


# ---------------------------------------------------------------- data


def load_rows(rebuild: bool = False) -> pd.DataFrame:
    if CACHE.exists() and not rebuild:
        return pd.read_parquet(CACHE)
    con = connect()
    df = pd.concat([build_rows(con, "M"), build_rows(con, "W")], ignore_index=True)
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(CACHE)
    return df


def add_context(df: pd.DataFrame) -> pd.DataFrame:
    """Charter of each match and the opponent's modal hand (raw columns are noisy)."""
    con = connect()
    m = con.execute("SELECT match_id, charted_by FROM matches").df()
    hands = con.execute(
        "SELECT player1 AS p, player1_hand AS h FROM matches "
        "UNION ALL SELECT player2, player2_hand FROM matches").df()
    hands["h"] = hands.h.fillna("").str.strip().str.upper()
    hands = hands[hands.h.isin(["R", "L"])]
    modal = hands.groupby("p").h.agg(lambda s: s.value_counts().index[0])
    df = df.merge(m, on="match_id", how="left")
    df["charter"] = df.charted_by.fillna("").str.strip().str.lower()
    df["opp_hand"] = df.opponent.map(modal).fillna("R")
    return df


def pair_key(a: str, b: str) -> tuple:
    return (a, b) if a < b else (b, a)


def half_of(a: str, b: str) -> int:
    """Deterministic split of unordered pairs into two halves, for cross-fitting."""
    k = "|".join(pair_key(a, b))
    return zlib.crc32(k.encode()) % 2


# ---------------------------------------------------------------- step 1


def coverage(df: pd.DataFrame) -> pd.DataFrame:
    m = df.drop_duplicates("match_id").copy()
    m["a"], m["b"] = zip(*[pair_key(x, y) for x, y in zip(m.player, m.opponent)])
    last = df.groupby(["gender", "player"]).year.max()
    g = m.groupby(["gender", "a", "b"]).agg(
        n=("match_id", "size"), y0=("year", "min"), y1=("year", "max"),
        slam=("tier", lambda s: int((s == "Grand Slam").sum())),
        hard=("surface", lambda s: int((s == "Hard").sum())),
    ).reset_index()
    g["active"] = [
        last.get((gd, a), 0) >= ACTIVE_SINCE and last.get((gd, b), 0) >= ACTIVE_SINCE
        for gd, a, b in zip(g.gender, g.a, g.b)
    ]
    return g.sort_values("n", ascending=False)


# ---------------------------------------------------------------- step 2


def _shrunk_offset(d: pd.DataFrame, col: str, dev_col: str, k: float) -> np.ndarray:
    """Player-by-``col`` mean deviation, shrunk, excluding matches against this opponent."""
    off = np.zeros(len(d))
    for _, idx in d.groupby(["gender", "player"]).indices.items():
        key, dev, opp = d[col].values[idx], d[dev_col].values[idx], d.opponent.values[idx]
        for j, i in enumerate(idx):
            ok = (key == key[j]) & (opp != opp[j])
            n = ok.sum()
            off[i] = dev[ok].sum() / (n + k) if n else 0.0
    return off


def baseline(df: pd.DataFrame, feat: str, surface: bool = True,
             hand: bool = True) -> pd.DataFrame:
    """Residual of each (match, player) side against its no-rivalry expectation."""
    d = df[df[f"{feat}__n"] >= MIN_DEN][
        ["match_id", "gender", "player", "opponent", "date", "surface", "opp_hand",
         "charter", feat]
    ].rename(columns={feat: "y"}).copy()
    d["t"] = d.date.values.astype("datetime64[D]").astype(np.int64)
    d = d.reset_index(drop=True)

    # (a) player's own window mean, excluding matches against this opponent
    mu = np.full(len(d), np.nan)
    for _, idx in d.groupby(["gender", "player"]).indices.items():
        t, y, opp = d.t.values[idx], d.y.values[idx], d.opponent.values[idx]
        for k, i in enumerate(idx):
            ok = (np.abs(t - t[k]) <= WINDOW_DAYS) & (opp != opp[k])
            if ok.sum() >= MIN_WINDOW:
                mu[i] = y[ok].mean()
    d["mu"] = mu
    d = d[~np.isnan(d.mu)].reset_index(drop=True)
    d["dev"] = d.y - d.mu

    # (b) player-by-surface and player-by-opponent-hand offsets, shrunk, excluding this
    # opponent. Hand matters because a lefty rival changes the geometry for everyone,
    # and "A against lefties" is not a rivalry finding.
    d["s_off"] = _shrunk_offset(d, "surface", "dev", SURF_SHRINK) if surface else 0.0
    d["dev1"] = d.dev - d.s_off
    d["h_off"] = _shrunk_offset(d, "opp_hand", "dev1", SURF_SHRINK) if hand else 0.0
    d["dev2"] = d.dev1 - d.h_off

    # (c) opponent effect: how everyone else deviates against this opponent, in window
    # Its sampling variance is kept too: every meeting of a pair shares nearly the same
    # opponent estimate, so its error is common to them and would otherwise read as a
    # rivalry effect. The placebo below can't see it (different opponents).
    o_eff, o_var = np.zeros(len(d)), np.zeros(len(d))
    for _, idx in d.groupby(["gender", "opponent"]).indices.items():
        t, dev, who = d.t.values[idx], d.dev2.values[idx], d.player.values[idx]
        for k, i in enumerate(idx):
            ok = (np.abs(t - t[k]) <= WINDOW_DAYS) & (who != who[k])
            n = ok.sum()
            o_eff[i] = dev[ok].sum() / (n + OPP_SHRINK) if n else 0.0
            o_var[i] = n * dev[ok].var() / (n + OPP_SHRINK) ** 2 if n >= 2 else 0.0
    d["o_eff"], d["o_var"] = o_eff, o_var
    d["pred"] = d.mu + d.s_off + d.h_off + d.o_eff
    d["r"] = d.y - d.pred
    return d


# ---------------------------------------------------------------- step 3


def _cross_moments(groups: list) -> tuple:
    """Sum over groups of (sum_{i!=j} r_i r_j) and the count of such products.

    Each group is weighted by (k-1) products per member, like the one-way ANOVA, but
    the estimator needs no balance or normality: off-diagonal products have
    expectation tau^2 when match noise is independent across matches.
    """
    num = den = 0.0
    for r in groups:
        k = len(r)
        if k < 2:
            continue
        s = r.sum()
        num += s * s - (r * r).sum()
        den += k * (k - 1)
    return num, den


def _cross_moments_diff(groups: list, charters: list) -> tuple:
    """As ``_cross_moments`` but only over meeting pairs typed by different charters."""
    num = den = 0.0
    for r, c in zip(groups, charters):
        for i in range(len(r)):
            for j in range(len(r)):
                if i != j and c[i] != c[j] and c[i] and c[j]:
                    num += r[i] * r[j]
                    den += 1
    return num, den


def placebo_groups(d: pd.DataFrame, pairs: dict) -> list:
    """For each directed pair's meetings, the same player's nearest-date non-rival match.

    The stand-in is taken on the same surface against an opponent of the same hand when
    one exists, so it shares the surface and hand offsets (and their estimation error)
    with the meeting it replaces, as well as the player's window mean.
    """
    by_player = {k: v for k, v in d.groupby(["gender", "player"]).indices.items()}
    out = []
    for (g, a, b), idx in pairs.items():
        pool = by_player[(g, a)]
        pool = pool[d.opponent.values[pool] != b]
        if len(pool) < len(idx):
            out.append(np.array([]))
            continue
        used, grp = set(), []
        tp = d.t.values[pool]
        sp, hp = d.surface.values[pool], d.opp_hand.values[pool]
        for i in idx:
            same = (sp == d.surface.values[i]) & (hp == d.opp_hand.values[i])
            order = np.lexsort((np.abs(tp - d.t.values[i]), ~same))
            for o in order:
                # never pair two placebo matches against the same opponent, or the
                # placebo would itself contain small rivalries
                j = pool[o]
                if j in used or any(d.opponent.values[j] == d.opponent.values[u] for u in used):
                    continue
                used.add(j)
                grp.append(d.r.values[j])
                break
        out.append(np.array(grp))
    return out


def variance_components(d: pd.DataFrame, rng, boot: int = BOOT) -> dict:
    pairs = {k: v for k, v in d.groupby(["gender", "player", "opponent"]).indices.items()
             if len(v) >= 2}
    keys = list(pairs)
    grp = [d.r.values[pairs[k]] for k in keys]
    plc = placebo_groups(d, {k: pairs[k] for k in keys})
    var = float(np.mean(d.r.values ** 2))

    def est(gs, ps):
        n1, d1 = _cross_moments(gs)
        n2, d2 = _cross_moments(ps)
        return n1 / d1, n2 / d2

    tp, tpl = est(grp, plc)
    # shared opponent-estimate error, as an expected cross product
    sd_o = [np.sqrt(d.o_var.values[pairs[k]]) for k in keys]
    n3, d3 = _cross_moments(sd_o)
    toe = n3 / d3
    tpl = tpl + toe
    nd, dd = _cross_moments_diff(grp, [d.charter.values[pairs[k]] for k in keys])
    icc_diff = (nd / dd - tpl) / var if dd else float("nan")
    boots = []
    # bootstrap over unordered pairs (both directions travel together)
    ukeys = sorted({(k[0],) + pair_key(k[1], k[2]) for k in keys})
    members = defaultdict(list)
    for i, k in enumerate(keys):
        members[(k[0],) + pair_key(k[1], k[2])].append(i)
    for _ in range(boot):
        pick = rng.integers(0, len(ukeys), len(ukeys))
        ii = [i for p in pick for i in members[ukeys[p]]]
        gs = [grp[i] for i in ii]
        ps = [plc[i] for i in ii]
        a, b = est(gs, ps)
        so = [sd_o[i] for i in ii]
        n3b, d3b = _cross_moments(so)
        boots.append((a - b - n3b / d3b) / var)
    icc = (tp - tpl) / var
    lo, hi = np.percentile(boots, [5, 95]) if boots else (np.nan, np.nan)
    return {"n_pairs": len(keys), "n_sides": int(sum(len(v) for v in pairs.values())),
            "resid_sd": var ** 0.5, "tau_pair": tp, "tau_placebo": tpl, "tau_opp_err": toe,
            "icc": icc, "icc_lo": lo, "icc_diff_charter": icc_diff, "icc_hi": hi,
            "pair_sd": max(tp - tpl, 0) ** 0.5}


def meetings_needed(icc: float, rel: float) -> float:
    if icc <= 0:
        return float("inf")
    return rel / (1 - rel) * (1 - icc) / icc


# ---------------------------------------------------------------- step 4


def holdout(d: pd.DataFrame, icc_by_half: dict) -> pd.DataFrame:
    """Chronological one-step-ahead scoring for every directed pair with 2+ meetings."""
    rows = []
    for (g, a, b), idx in d.groupby(["gender", "player", "opponent"]).indices.items():
        if len(idx) < 2:
            continue
        idx = idx[np.argsort(d.t.values[idx])]
        icc = max(icc_by_half[half_of(a, b)], 0.0)
        r, y, mu = d.r.values[idx], d.y.values[idx], d.mu.values[idx]
        ch = d.charter.values[idx]
        for j in range(1, len(idx)):
            prior = r[:j]
            w = j * icc / (1 + (j - 1) * icc) if icc > 0 else 0.0
            rows.append({
                "gender": g, "player": a, "opponent": b, "j": j,
                # typed by someone who charted none of the earlier meetings, so a
                # charter's habits can't carry the prediction
                "new_charter": bool(ch[j]) and ch[j] not in set(ch[:j]),
                "e_base": r[j],                      # baseline error
                "e_h2h": r[j] - w * prior.mean(),    # baseline + shrunk rivalry term
                "e_raw": y[j] - y[:j].mean(),        # "in their meetings" average
                "e_prof": y[j] - mu[j],              # player's own profile only
            })
    return pd.DataFrame(rows)


def score_holdout(h: pd.DataFrame, rng) -> pd.DataFrame:
    bins = [(1, 1, "1"), (2, 3, "2-3"), (4, 6, "4-6"), (7, 999, "7+")]
    out = []
    for lo, hi, lab in bins + [(1, 999, "all")]:
        s = h[(h.j >= lo) & (h.j <= hi)]
        if len(s) < 30:
            continue
        gain = 1 - (s.e_h2h ** 2).mean() / (s.e_base ** 2).mean()
        raw = 1 - (s.e_raw ** 2).mean() / (s.e_prof ** 2).mean()
        # bootstrap over directed pairs
        keys = s.groupby(["player", "opponent"]).indices
        vals = list(keys.values())
        gb = []
        for _ in range(BOOT):
            ii = np.concatenate([vals[k] for k in rng.integers(0, len(vals), len(vals))])
            t = s.iloc[ii]
            gb.append(1 - (t.e_h2h ** 2).mean() / (t.e_base ** 2).mean())
        sn = s[s.new_charter]
        gain_nc = (1 - (sn.e_h2h ** 2).mean() / (sn.e_base ** 2).mean()
                   if len(sn) >= 30 else float("nan"))
        out.append({"meetings_before": lab, "n": len(s), "gain": gain,
                    "n_new_charter": len(sn), "gain_new_charter": gain_nc,
                    "gain_lo": np.percentile(gb, 5), "gain_hi": np.percentile(gb, 95),
                    "raw_vs_profile": raw})
    return pd.DataFrame(out)


# ---------------------------------------------------------------- steps 5-6


def pair_effects(d: pd.DataFrame, icc: float, a: str, b: str) -> dict:
    """Shrunk rivalry effect of A against B, its z, and what the numbers look like."""
    s = d[(d.player == a) & (d.opponent == b)]
    k = len(s)
    if k == 0:
        return {}
    w = k * icc / (1 + (k - 1) * icc) if icc > 0 else 0.0
    se_raw = s.r.std(ddof=1) / k ** 0.5 if k > 1 else float("nan")
    allp = d[d.player == a]
    return {"k": k, "actual": s.y.mean(), "expected": s.pred.mean(),
            "profile": allp.y.mean(), "raw_effect": s.r.mean(),
            "shrunk": w * s.r.mean(), "z": s.r.mean() / se_raw if se_raw else float("nan")}


# Contenders for the Australian Open: the 2026 year-end top 10s (published lists,
# checked 2026-12-29), plus Djokovic, still charted in late 2026. Any two of them can
# meet from the fourth round on; the top eight seeds only from the quarterfinals.
CONTENDERS = {
    "M": ["Alexander Zverev", "Jannik Sinner", "Carlos Alcaraz", "Ben Shelton",
          "Daniil Medvedev", "Arthur Fils", "Flavio Cobolli", "Frances Tiafoe",
          "Taylor Fritz", "Rafael Jodar", "Novak Djokovic"],
    "W": ["Elena Rybakina", "Mirra Andreeva", "Aryna Sabalenka", "Coco Gauff",
          "Jessica Pegula", "Elina Svitolina", "Linda Noskova", "Karolina Muchova",
          "Iga Swiatek", "Marta Kostyuk"],
}
EXAMPLE = ("M", "Jannik Sinner", "Carlos Alcaraz")
FDR_Q = 0.10  # Benjamini-Hochberg level across every contender pair x statistic


def t_pvalue(t: float, df: int) -> float:
    """Two-sided Student-t p-value (no scipy here): integrate the density numerically.

    A pair with four meetings has three degrees of freedom, whose tails are far heavier
    than the normal's, so a z cut would flag a lot of noise in the short rivalries.
    """
    if not np.isfinite(t) or df < 1:
        return float("nan")
    c = math.exp(math.lgamma((df + 1) / 2) - math.lgamma(df / 2)) / math.sqrt(df * math.pi)
    x = np.linspace(0.0, abs(t), 4001)
    dens = c * (1 + x * x / df) ** (-(df + 1) / 2)
    inner = float(np.sum((dens[1:] + dens[:-1]) / 2 * np.diff(x)))
    return max(0.0, 1.0 - 2.0 * inner)


def bh(p: np.ndarray, q: float) -> np.ndarray:
    p = np.asarray(p, float)
    n = len(p)
    order = np.argsort(p)
    passed = p[order] <= q * np.arange(1, n + 1) / n
    keep = np.zeros(n, bool)
    if passed.any():
        keep[order[: np.max(np.nonzero(passed)) + 1]] = True
    return keep


def pair_table(resid: dict, vc: pd.DataFrame, g: str, a: str, b: str) -> pd.DataFrame:
    """Per feature, A's profile, the no-rivalry expectation, what happened, and the
    rivalry effect: raw, its z against match noise, and shrunk by the conservative
    (different-charter) ICC."""
    rows = []
    for f in FEATURE_NAMES:
        d = resid[(g, f)]
        s = d[(d.player == a) & (d.opponent == b)]
        k = len(s)
        if k < 2:
            continue
        icc = max(vc.loc[(g, f), "icc_diff_charter"], 0.0)
        rel = k * icc / (1 + (k - 1) * icc) if icc > 0 else 0.0
        se = s.r.std(ddof=1) / k ** 0.5
        rows.append({"player": a, "opponent": b, "feature": f, "meetings": k,
                     "profile": d[d.player == a].y.mean(), "expected": s.pred.mean(),
                     "actual": s.y.mean(), "rivalry_raw": s.r.mean(),
                     "z": s.r.mean() / se if se > 0 else float("nan"),
                     "p": t_pvalue(s.r.mean() / se, k - 1) if se > 0 else float("nan"),
                     "charter_safe": icc > 0,
                     "reliability": rel, "rivalry_shrunk": rel * s.r.mean()})
    return pd.DataFrame(rows)


def contenders(cov: pd.DataFrame, resid: dict, vc: pd.DataFrame) -> pd.DataFrame:
    pairs, tables = [], []
    for g, names in CONTENDERS.items():
        s = cov[(cov.gender == g) & cov.a.isin(names) & cov.b.isin(names) & (cov.n >= 4)]
        for _, p in s.iterrows():
            t = pd.concat([pair_table(resid, vc, g, p.a, p.b),
                           pair_table(resid, vc, g, p.b, p.a)])
            t["pair_id"] = len(pairs)
            pairs.append((g, p))
            tables.append(t)
    allt = pd.concat(tables, ignore_index=True)
    # statistics whose rivalry signal does not survive the different-charter check are
    # charting habits, not tennis: they are never flagged
    test = allt[allt.charter_safe & allt.p.notna()].copy()
    test["flag"] = bh(test.p.values, FDR_Q)
    out = []
    for i, (g, p) in enumerate(pairs):
        t = allt[allt.pair_id == i]
        f = test[(test.pair_id == i) & test.flag]
        out.append({
            "gender": g, "pair": f"{p.a} – {p.b}", "meetings": p.n,
            "years": f"{int(p.y0)}–{int(p.y1)}", "slam": p.slam, "hard": p.hard,
            "median_reliability": t.reliability.median(), "n_flags": len(f),
            "flags": "; ".join(
                f"{r.player.split()[-1]} {LABEL[r.feature]} "
                f"{100 * r.actual:.1f}% vs {100 * r.expected:.1f}% expected"
                for r in f.itertuples()),
        })
    print(f"contender tests: {len(test)}, flagged at q={FDR_Q}: {int(test.flag.sum())}")
    return pd.DataFrame(out).sort_values(["gender", "meetings"], ascending=[True, False])


# ---------------------------------------------------------------- figures


def fig_icc(vc: pd.DataFrame, path: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 5.2), sharex=True)
    for ax, g in zip(axes, ("M", "W")):
        s = vc[vc.gender == g].sort_values("icc")
        y = np.arange(len(s))
        ax.errorbar(s.icc, y, xerr=[s.icc - s.icc_lo, s.icc_hi - s.icc], fmt="o",
                    color="#2a6f97", ecolor="#9cc3d5", capsize=2)
        ax.axvline(0, color="#888", lw=0.8)
        ax.set_yticks(y)
        ax.set_yticklabels([LABEL[f] for f in s.feature], fontsize=8)
        ax.set_title(f"{GLABEL[g]}: rivalry share of match-to-match variance")
        ax.set_xlabel("matchup ICC (pair minus placebo), 90% pair bootstrap")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def fig_holdout(hs: pd.DataFrame, feats: list, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(7.5, 4.6))
    order = ["1", "2-3", "4-6", "7+"]
    for (g, f), s in hs[hs.feature.isin(feats)].groupby(["gender", "feature"]):
        s = s.set_index("meetings_before").reindex(order).dropna(subset=["gain"])
        ax.plot(s.index, 100 * s.gain, marker="o",
                ls="-" if g == "M" else "--", label=f"{GLABEL[g]}: {LABEL[f]}")
    ax.axhline(0, color="#888", lw=0.8)
    ax.set_xlabel("charted meetings before the one predicted")
    ax.set_ylabel("held-out error removed vs. no-rivalry baseline (%)")
    ax.legend(fontsize=7, ncol=1, frameon=False)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


# ---------------------------------------------------------------- main


def pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def main() -> None:
    rng = np.random.default_rng(SEED)
    rebuild = "--rebuild" in sys.argv
    df = add_context(load_rows(rebuild))
    cov = coverage(df)
    if "--report-only" in sys.argv and RESULTS.exists():
        resid, vc, hs, sens = pd.read_pickle(RESULTS)
        report(cov, resid, vc, hs, sens)
        return

    resid = {}
    vc_rows, hs_rows, sens_rows = [], [], []
    for g in ("M", "W"):
        dg = df[df.gender == g]
        for f in FEATURE_NAMES:
            d = baseline(dg, f, surface=True)
            resid[(g, f)] = d
            v = variance_components(d, rng)
            v.update(gender=g, feature=f)
            vc_rows.append(v)
            # cross-fitted ICC for the held-out test
            halves = {}
            for hh in (0, 1):
                keep = [half_of(a, b) != hh for a, b in zip(d.player, d.opponent)]
                halves[hh] = variance_components(d[keep].reset_index(drop=True), rng, 0)["icc"]
            h = holdout(d, halves)
            sc = score_holdout(h, rng)
            sc["gender"], sc["feature"] = g, f
            hs_rows.append(sc)
            # sensitivities: drop the surface term, drop the hand term
            v0 = variance_components(baseline(dg, f, surface=False), rng, 0)
            v1 = variance_components(baseline(dg, f, hand=False), rng, 0)
            sens_rows.append({"gender": g, "feature": f, "icc": v["icc"],
                              "icc_no_surface": v0["icc"], "icc_no_hand": v1["icc"],
                              "icc_diff_charter": v["icc_diff_charter"]})
            print(f"{g} {f:15s} icc={v['icc']:+.3f} [{v['icc_lo']:+.3f},{v['icc_hi']:+.3f}] "
                  f"diff_charter={v['icc_diff_charter']:+.3f} "
                  f"gain_all={sc[sc.meetings_before == 'all'].gain.values}", flush=True)
    vc = pd.DataFrame(vc_rows)
    hs = pd.concat(hs_rows, ignore_index=True)
    sens = pd.DataFrame(sens_rows)
    vc["n50"] = [meetings_needed(i, 0.5) for i in vc.icc]
    vc["n70"] = [meetings_needed(i, 0.7) for i in vc.icc]
    pd.to_pickle((resid, vc, hs, sens), RESULTS)
    report(cov, resid, vc, hs, sens)


def baseline_value(resid: dict) -> pd.DataFrame:
    """What the no-history expectation buys over the player's own profile.

    Scored on rivalry meetings (directed pairs with 2+), the matches a head-to-head page
    would show: 1 - MSE(residual) / MSE(value - own window mean). Needs no history
    between the two, so it is available for any pair in a draw.
    """
    out = []
    for (g, f), d in resid.items():
        n = d.groupby(["player", "opponent"]).y.transform("size")
        s = d[n >= 2]
        out.append({"gender": g, "feature": f,
                    "opp_gain": 1 - (s.r ** 2).mean() / ((s.y - s.mu) ** 2).mean(),
                    "shift_sd": (s.pred - s.mu).std()})
    return pd.DataFrame(out)


def report(cov, resid, vc, hs, sens) -> None:
    vc["n50_diff_charter"] = [meetings_needed(i, 0.5) for i in vc.icc_diff_charter]
    vci = vc.set_index(["gender", "feature"])
    cont = contenders(cov, resid, vci)
    g, a, b = EXAMPLE
    ex = pd.concat([pair_table(resid, vci, g, a, b), pair_table(resid, vci, g, b, a)])

    REPORTS.mkdir(exist_ok=True)
    FIG.mkdir(exist_ok=True)
    cov.to_csv(REPORTS / "head_to_head_pairs.csv", index=False)
    fig_icc(vc, FIG / "head_to_head_icc.png")
    fig_holdout(hs, ["slice_pct", "fh_share", "serve_won"], FIG / "head_to_head_holdout.png")
    write_report(cov, vc, hs, sens, cont, ex, baseline_value(resid))


def _fmt_n(x: float) -> str:
    return "never" if not np.isfinite(x) or x > 99 else f"{x:.0f}"


def write_report(cov, vc, hs, sens, cont, ex, bv) -> None:
    md = ["# Head-to-head feasibility\n",
          "Generated by `experiments/head_to_head/run.py`. See the folder README for "
          "the method and the reading.\n",
          "## 1. Coverage: pairs with k+ charted meetings\n",
          "| tour | 2+ | 3+ | 5+ | 8+ | 10+ | 15+ | of which active (5+) |",
          "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for g in ("M", "W"):
        c = cov[cov.gender == g]
        cells = [str(int((c.n >= k).sum())) for k in (2, 3, 5, 8, 10, 15)]
        md.append(f"| {GLABEL[g]} | " + " | ".join(cells)
                  + f" | {int(((c.n >= 5) & c.active).sum())} |")
    md.append(f"\nActive = both players charted in {ACTIVE_SINCE} or later. "
              "Full list in `reports/head_to_head_pairs.csv`.\n")
    md += ["## 2–3. Rivalry share of residual variance (matchup ICC)\n",
           "Residual = match side minus (own +-2y mean + surface and opponent-hand "
           "offsets + the opponent's effect on everyone else). ICC = (between-meeting "
           "covariance - placebo - shared opponent-estimate error) / residual variance. "
           "`diff charter` counts only meeting pairs typed by different charters, the "
           "conservative estimate. Meetings = needed for the pair mean to be 50% signal.\n",
           "| tour | statistic | resid sd | ICC [90%] | ICC diff charter | no surface term "
           "| no hand term | meetings (50%) | meetings, diff charter (50%) |",
           "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    sv = sens.set_index(["gender", "feature"])
    for r in vc.itertuples():
        se = sv.loc[(r.gender, r.feature)]
        md.append(f"| {GLABEL[r.gender]} | {LABEL[r.feature]} | {100 * r.resid_sd:.1f} pts "
                  f"| {r.icc:+.3f} [{r.icc_lo:+.3f}, {r.icc_hi:+.3f}] "
                  f"| {r.icc_diff_charter:+.3f} | {se.icc_no_surface:+.3f} "
                  f"| {se.icc_no_hand:+.3f} | {_fmt_n(r.n50)} | {_fmt_n(r.n50_diff_charter)} |")
    md += ["\n## 4. Held out: next-meeting error removed by the rivalry term\n",
           "Gain = 1 - MSE(baseline + shrunk earlier-meeting residuals) / MSE(baseline). "
           "`new charter` scores only meetings typed by someone who charted none of the "
           "earlier ones. `raw vs profile` = 1 - MSE(raw average of earlier meetings) / "
           "MSE(player's own +-2y profile): what printing the naive H2H number buys.\n",
           "| tour | statistic | 1 | 2-3 | 4-6 | 7+ | all [90%] | all, new charter "
           "| raw vs profile |",
           "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for (g, f), s in hs.groupby(["gender", "feature"], sort=False):
        s = s.set_index("meetings_before")
        cell = [f"{100 * s.gain.get(k):+.1f}%" if k in s.index else "–"
                for k in ("1", "2-3", "4-6", "7+")]
        al = s.loc["all"]
        md.append(f"| {GLABEL[g]} | {LABEL[f]} | " + " | ".join(cell)
                  + f" | {100 * al.gain:+.1f}% [{100 * al.gain_lo:+.1f}, "
                  f"{100 * al.gain_hi:+.1f}] | {100 * al.gain_new_charter:+.1f}% "
                  f"| {100 * al.raw_vs_profile:+.1f}% |")
    md += ["\n## 4b. What the opponent adjustment alone buys (no history needed)\n",
           "On the same rivalry meetings: 1 - MSE(no-rivalry expectation) / MSE(player's "
           "own profile), and the typical size of that shift.\n",
           "| tour | statistic | error removed | typical shift |", "| --- | --- | --- | --- |"]
    for r in bv.itertuples():
        md.append(f"| {GLABEL[r.gender]} | {LABEL[r.feature]} | {100 * r.opp_gain:+.1f}% "
                  f"| {100 * r.shift_sd:.1f} pts |")
    md += ["\n## 5. Contender pairs (2026 year-end top 10s + Djokovic), 4+ meetings\n",
           f"Flags: rivalry effects that survive Benjamini-Hochberg at q = {FDR_Q} across "
           "every pair x statistic here (t-test on the meetings' residuals), on statistics "
           "that pass the different-charter check. Actual vs expected in their meetings.\n",
           "| tour | pair | meetings | years | at slams | on hard | median reliability "
           "| flags |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in cont.itertuples():
        md.append(f"| {GLABEL[r.gender]} | {r.pair} | {r.meetings} | {r.years} | {r.slam} "
                  f"| {r.hard} | {r.median_reliability:.2f} | {r.flags or '–'} |")
    md += [f"\n## 6. Worked example: {EXAMPLE[1]} – {EXAMPLE[2]}\n",
           "| player | statistic | meetings | profile | expected vs this opponent "
           "| actual | rivalry (raw) | p | reliability | rivalry (shrunk) |",
           "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in ex.itertuples():
        md.append(f"| {r.player} | {LABEL[r.feature]} | {r.meetings} "
                  f"| {100 * r.profile:.1f}% | {100 * r.expected:.1f}% "
                  f"| {100 * r.actual:.1f}% | {100 * r.rivalry_raw:+.1f} | {r.p:.3f} "
                  f"| {r.reliability:.2f} | {100 * r.rivalry_shrunk:+.1f} |")
    md += ["", "![ICC](figures/head_to_head_icc.png)", "",
           "![held out](figures/head_to_head_holdout.png)", ""]
    (REPORTS / "head_to_head.md").write_text("\n".join(md) + "\n")
    print("wrote", REPORTS / "head_to_head.md")


if __name__ == "__main__":
    main()
