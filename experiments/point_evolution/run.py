"""How pro tennis points changed, with player identity set aside.

Run:  uv run python experiments/point_evolution/run.py

Writes reports/point_evolution.md, reports/point_evolution_periods.csv and
reports/figures/point_evolution_{trends,points,surfaces,map}.png.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from features import FEATURES, POINT_TYPES, build_performances  # noqa: E402
from profiles import NAMES, period_label, player_spread, prepare, profiles  # noqa: E402
from shape import chain_fit, dist, neighbor_joining, pca, spearman  # noqa: E402

from match_charting_project.analysis.coverage import connect  # noqa: E402
from match_charting_project.paths import PROJECT_ROOT  # noqa: E402

REPORT = PROJECT_ROOT / "reports" / "point_evolution.md"
FIG = PROJECT_ROOT / "reports" / "figures"
GLABEL = {"M": "Men", "W": "Women"}
COLOR = {"M": "#257de0", "W": "#f47230"}     # dataviz reference slots 1 and 2
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
F = len(FEATURES)
# Charters who chart every era. Their matches alone are a within-charter check: a change
# that appears only between charters, not within these three, is about how people chart.
SPAN_CHARTERS = ("Edo", "Isaac", "BG")
EARLY, LATE = (1985, 1995), (2015, 2025)      # period starts compared in the change table
TREND_FEATURES = ["serve_volley", "net", "ret_slice", "ret_deep", "forehand", "plus1_fh",
                  "drop", "unreturned"]


def style(ax):
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#bbbbbb")
    ax.tick_params(colors=INK2, labelsize=8)


def scaled(pr, sd):
    """(point estimate, bootstrap replicates) in between-player SD units, features only."""
    return pr[0][:F] / sd, pr[1][:, :F] / sd


def corrected_distance(a, b):
    """Distance between two profiles with the sampling noise of both taken out.

    The raw distance between two noisy profiles is inflated by their noise. Subtracting the
    bootstrap variance of each gives an estimate of the true squared gap (floored at 0).
    Returns (corrected distance, noise scale): a gap below its noise scale is not resolved.
    """
    noise2 = a[1].var(0).sum() + b[1].var(0).sum()
    gap2 = np.linalg.norm(a[0] - b[0]) ** 2 - noise2
    return float(np.sqrt(max(gap2, 0.0))), float(np.sqrt(noise2))


def change(pr, sd):
    e = [p for p in pr if EARLY[0] <= p <= EARLY[1]]
    lt = [p for p in pr if LATE[0] <= p <= LATE[1]]
    return (np.mean([pr[p][0] for p in lt], 0) - np.mean([pr[p][0] for p in e], 0)) / sd


def coverage_table(d, g):
    rows = []
    for p, x in d.groupby("per"):
        w = x.groupby("player").points.sum()
        w = w / w.sum()
        m = x.drop_duplicates("match_id")
        rows.append({
            "period": period_label(p, g), "matches": len(m), "players": x.player.nunique(),
            "effective players": round(1 / (w ** 2).sum(), 1),
            "top-3 share": f"{w.nlargest(3).sum():.0%}",
            "top 3": ", ".join(n.split()[-1] for n in w.nlargest(3).index),
            "QF or later": f"{m['round'].isin(['QF', 'SF', 'F']).mean():.0%}",
            "slams": f"{(m.tier == 'Grand Slam').mean():.0%}",
            "grass": f"{(m.surface == 'Grass').mean():.0%}",
            "charters": m.charted_by.nunique(),
            "top charter": f"{m.charted_by.value_counts(normalize=True).iloc[0]:.0%}",
        })
    return pd.DataFrame(rows)


def md_table(df: pd.DataFrame) -> list:
    cols = list(df.columns)
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in df.itertuples(index=False):
        out.append("| " + " | ".join(str(v) for v in r) + " |")
    return out


def fig_trends(res, path):
    fig, axes = plt.subplots(2, 4, figsize=(13, 6), sharex=True)
    for ax, f in zip(axes.flat, TREND_FEATURES):
        k = NAMES.index(f)
        for g, r in res.items():
            pers = sorted(r["pr"])
            x = np.array(pers) + 2.5
            y = np.array([r["pr"][p][0][k] for p in pers]) * 100
            lo, hi = (np.array([np.percentile(r["pr"][p][1][:, k], q) for p in pers]) * 100
                      for q in (5, 95))
            ax.fill_between(x, lo, hi, color=COLOR[g], alpha=0.15, lw=0)
            ax.plot(x, y, color=COLOR[g], lw=2, marker="o", ms=4, label=GLABEL[g])
        ax.set_title(FEATURES[f][2], fontsize=10, color=INK, loc="left")
        ax.yaxis.set_major_formatter(lambda v, _: f"{v:.1f}%" if f == "drop" else f"{v:.0f}%")
        style(ax)
    axes[0, 0].legend(frameon=False, fontsize=8)
    fig.suptitle("Adjusted share by period, 90% band from resampling players", fontsize=11,
                 color=INK, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def fig_points(res, path):
    keys = list(POINT_TYPES)
    shades = ["#0b3d73", "#1a5fb4", "#257de0", "#6fa9ec", "#a9cdf5", "#c9c9c9", "#a3a3a3",
              "#7a7a7a"]
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6), sharey=True)
    for ax, (g, r) in zip(axes, res.items()):
        pers = sorted(r["pr"])
        Y = np.array([[r["pr"][p][0][NAMES.index(k)] for k in keys] for p in pers]).T
        Y = Y / Y.sum(0)
        x = np.array(pers) + 2.5
        ax.stackplot(x, Y * 100, colors=shades, edgecolor="white", lw=1)
        ax.set_title(GLABEL[g], fontsize=10, color=INK, loc="left")
        ax.set_xlim(x[0], x[-1])
        ax.set_ylim(0, 100)
        ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
        style(ax)
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in shades]
    fig.legend(handles[::-1], list(POINT_TYPES.values())[::-1], loc="center right",
               frameon=False, fontsize=8)
    fig.suptitle("What kind of point it was (adjusted, share of all points)", fontsize=11,
                 color=INK, x=0.01, ha="left")
    fig.tight_layout(rect=(0, 0, 0.84, 1))
    fig.savefig(path, dpi=120)
    plt.close(fig)


def fig_surfaces(res, path):
    pairs = [("Clay", "Grass", "#257de0"), ("Grass", "Hard", "#00b894"),
             ("Clay", "Hard", "#6a4ce2")]
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.2), sharey=True)
    for ax, (g, r) in zip(axes, res.items()):
        ends = []
        for a, b, c in pairs:
            rows = r["surf"][(a, b)]
            x = np.array([p for p, *_ in rows]) + 2.5
            y = np.array([v for _, v, _ in rows])
            nz = np.array([n for *_, n in rows])
            ax.plot(x, y, color=c, lw=2, marker="o", ms=4)
            ax.plot(x, nz, color=c, lw=1, ls=":", alpha=0.7)
            ends.append([y[-1], x[-1], f"{a}–{b}"])
        ends.sort()
        for i in range(1, len(ends)):                  # keep end labels from colliding
            ends[i][0] = max(ends[i][0], ends[i - 1][0] + 0.7)
        for y, x, lab in ends:
            ax.annotate(lab, (x, y), xytext=(5, 0), textcoords="offset points",
                        fontsize=8, color=INK, va="center")
        ax.set_title(GLABEL[g], fontsize=10, color=INK, loc="left")
        style(ax)
    axes[0].set_ylabel("gap, in between-player SDs", fontsize=8, color=INK2)
    fig.suptitle("How different the surfaces' tennis is (solid), against the noise in "
                 "measuring it (dotted)", fontsize=11, color=INK, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def fig_map(res, path):
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    for ax, (g, r) in zip(axes, res.items()):
        sc, ev = r["pc"], r["ev"]
        ax.plot(sc[:, 0], sc[:, 1], color=COLOR[g], lw=1.5, alpha=0.6)
        ax.scatter(sc[:, 0], sc[:, 1], color=COLOR[g], s=40, zorder=3, edgecolor="white")
        for (x, y), lab in zip(sc[:, :2], r["labels"]):
            ax.annotate(lab, (x, y), xytext=(5, 4), textcoords="offset points", fontsize=8,
                        color=INK)
        ax.set_xlabel(f"PC1 ({ev[0]:.0%}): {r['pc1_name']}", fontsize=8, color=INK2)
        ax.set_ylabel(f"PC2 ({ev[1]:.0%})", fontsize=8, color=INK2)
        ax.set_title(GLABEL[g], fontsize=10, color=INK, loc="left")
        style(ax)
    fig.suptitle("Each period as one point in shot-mix space (units: between-player SDs)",
                 fontsize=11, color=INK, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def pole(Vt_row, k=3):
    order = np.argsort(Vt_row)
    lo = [FEATURES[list(FEATURES)[i]][2] for i in order[:k]]
    hi = [FEATURES[list(FEATURES)[i]][2] for i in order[::-1][:k]]
    return lo, hi


def main() -> None:
    FIG.mkdir(parents=True, exist_ok=True)
    con = connect(read_only=True)
    perf = build_performances(con)
    res, csv_rows = {}, []
    md = ["# Point evolution: how pro tennis changed, players set aside", "",
          "*Generated by `experiments/point_evolution/run.py`. Every rate is adjusted: each "
          "player is capped at 3,000 points per period, and rates are recombined at a fixed "
          "surface x round mix. Distances are in between-player SDs: 1.0 is how far apart a "
          "typical pair of players sit on that feature.*", ""]

    for g in ("M", "W"):
        d = prepare(perf, g)
        sd = player_spread(d)
        sdF = sd[:F]
        pr = profiles(d, seed=1 if g == "M" else 2)
        pers = sorted(pr)
        labels = [period_label(p, g) for p in pers]
        raw = profiles(d, cap=None, boot=False)
        span = profiles(d[d.charted_by.isin(SPAN_CHARTERS)], boot=False)
        rest = profiles(d[~d.charted_by.isin(SPAN_CHARTERS)], boot=False)

        A = np.array([pr[p][0][:F] for p in pers]) / sdF
        D = dist(A)
        sc, ev, Vt = pca(A)
        if np.corrcoef(sc[:, 0], pers)[0, 1] < 0:
            sc[:, 0] *= -1
            Vt[0] *= -1
        lo, hi = pole(Vt[0])
        steps = [corrected_distance(scaled(pr[p], sdF), scaled(pr[q], sdF))
                 for p, q in zip(pers, pers[1:])]
        surf = profiles(d, by="surface", seed=3)
        sres = {}
        for a, b in (("Clay", "Grass"), ("Grass", "Hard"), ("Clay", "Hard")):
            sres[(a, b)] = [
                (p, *corrected_distance(scaled(surf[(p, a)], sdF), scaled(surf[(p, b)], sdF)))
                for p in pers if (p, a) in surf and (p, b) in surf
                and min(surf[(p, a)][2], surf[(p, b)][2]) >= 8]
        res[g] = dict(pr=pr, pc=sc, ev=ev, labels=labels, surf=sres,
                      pc1_name=f"{', '.join(lo[:2])} → {', '.join(hi[:2])}")

        for p in pers:
            m, bs, n = pr[p]
            for k, name in enumerate(NAMES):
                csv_rows.append({"gender": g, "period": period_label(p, g), "players": n,
                                 "feature": name, "value": m[k],
                                 "lo90": np.percentile(bs[:, k], 5),
                                 "hi90": np.percentile(bs[:, k], 95)})

        # ---- report sections
        md += [f"## {GLABEL[g]}", "", "### What got charted", ""]
        md += md_table(coverage_table(d, g)) + [""]

        ch = pd.DataFrame({"adjusted": change(pr, sd), "raw": change(raw, sd),
                           "3 all-era charters": change(span, sd),
                           "everyone else": change(rest, sd)}, index=NAMES)
        lab = {**{k: v[2] for k, v in FEATURES.items()},
               **{k: f"points: {v}" for k, v in POINT_TYPES.items()}, "rally_len": "rally length"}
        ch["robust"] = [
            "yes" if np.sign(r["3 all-era charters"]) == np.sign(r["adjusted"])
            and abs(r["3 all-era charters"]) >= 0.5 * abs(r["adjusted"]) else "**check**"
            for _, r in ch.iterrows()]
        first = [p for p in pers if EARLY[0] <= p <= EARLY[1]]
        last = [p for p in pers if LATE[0] <= p <= LATE[1]]
        # Double faults and unreturned serves appear as point types too; list them once.
        ch = ch.drop(index=["t_df", "t_unret"])
        rows = [NAMES.index(n) for n in ch.index]
        tab = pd.DataFrame({
            "feature": [lab[n] for n in ch.index],
            f"{period_label(first[0], g)} to {period_label(first[-1], g)}":
                [f"{np.mean([pr[p][0][k] for p in first]):.1%}" if n != "rally_len"
                 else f"{np.mean([pr[p][0][k] for p in first]):.2f}" for k, n in zip(rows, ch.index)],
            "2015 on": [f"{np.mean([pr[p][0][k] for p in last]):.1%}" if n != "rally_len"
                        else f"{np.mean([pr[p][0][k] for p in last]):.2f}"
                        for k, n in zip(rows, ch.index)],
            **{c: [f"{v:+.2f}" for v in ch[c]] for c in ch.columns[:4]},
            "holds within charter": list(ch["robust"]),
        })
        md += ["### Change, early periods to 2015 on", "",
               "Change columns are in between-player SDs. *Raw* drops the player cap and the "
               "fixed mix. *3 all-era charters* uses only the matches charted by "
               f"{', '.join(SPAN_CHARTERS)}, who chart every decade, so a change there is not "
               "a change in who is charting.", ""]
        md += md_table(tab) + [""]

        md += ["### Shape of the change", "",
               f"- PC1 carries **{ev[0]:.0%}** of the between-period variance and orders the "
               f"periods chronologically (Spearman **{spearman(sc[:, 0], pers):+.2f}**). Its "
               f"poles: {', '.join(lo)} at the old end; {', '.join(hi)} at the new end.",
               f"- PC2 carries {ev[1]:.0%}. Scores by period: "
               + ", ".join(f"{lb} {s:+.1f}" for lb, s in zip(labels, sc[:, 1])) + ".",
               f"- A time-ordered chain reproduces the direct distances at "
               f"**{chain_fit(D):.2f}** on average (1 = one straight path).",
               "- Step to the next period, noise-corrected (noise scale in brackets): "
               + ", ".join(f"{labels[i]}→{labels[i + 1]} **{s:.2f}** ({nz:.2f})"
                           for i, (s, nz) in enumerate(steps)) + ".",
               f"- Neighbour-joining tree: `{neighbor_joining(D, labels)}`", ""]
        md += ["### Surfaces as candidate lineages", "",
               "Noise-corrected gap between surfaces' adjusted profiles, period by period "
               "(noise scale in brackets; periods with fewer than 8 players on a surface "
               "left out).", ""]
        for (a, b), rows in sres.items():
            md.append(f"- **{a}–{b}**: " + ", ".join(
                f"{period_label(p, g)} {v:.1f} ({nz:.1f})" for p, v, nz in rows))
        md.append("")

    # men vs women
    both = pd.concat([prepare(perf, "M"), prepare(perf, "W")])
    sdb = player_spread(both)[:F]
    mw = [(p, *corrected_distance(scaled(res["M"]["pr"][p], sdb), scaled(res["W"]["pr"][p], sdb)))
          for p in sorted(res["W"]["pr"]) if p in res["M"]["pr"]]
    md += ["## Men against women", "",
           "Noise-corrected gap between the tours' adjusted profiles, in pooled between-player "
           "SDs: " + ", ".join(f"{period_label(p, 'W')} {v:.1f} ({nz:.1f})"
                               for p, v, nz in mw) + ".", ""]
    md += ["## Figures", "", "![trends](figures/point_evolution_trends.png)", "",
           "![points](figures/point_evolution_points.png)", "",
           "![surfaces](figures/point_evolution_surfaces.png)", "",
           "![map](figures/point_evolution_map.png)", ""]

    fig_trends(res, FIG / "point_evolution_trends.png")
    fig_points(res, FIG / "point_evolution_points.png")
    fig_surfaces(res, FIG / "point_evolution_surfaces.png")
    fig_map(res, FIG / "point_evolution_map.png")
    pd.DataFrame(csv_rows).to_csv(PROJECT_ROOT / "reports" / "point_evolution_periods.csv",
                                  index=False)
    REPORT.write_text("\n".join(md) + "\n")
    print(f"wrote {REPORT}")


if __name__ == "__main__":
    main()
