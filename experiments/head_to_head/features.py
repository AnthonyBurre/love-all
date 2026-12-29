"""Per-(match, player) rate features from the decoded point notation.

The same counters as ``player_styles/fingerprint.py``, kept per match instead of per
career, plus two outcome rates (serve and return points won). A head-to-head question
is a question about matches, so the unit here is one player's side of one match.
"""

import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

import pandas as pd  # noqa: E402

from match_charting_project.shots.notation import parse_point, stroke_kind  # noqa: E402

# (feature, numerator counter, denominator counter, label)
FEATURES = [
    ("serve_won", "serve_won", "serve_pts", "serve points won"),
    ("return_won", "return_won", "return_pts", "return points won"),
    ("serve_wide", "serve_4", "serve1_pts", "1st serves wide"),
    ("serve_t", "serve_6", "serve1_pts", "1st serves down the T"),
    ("ace_rate", "aces", "serve_pts", "aces per service point"),
    ("df_rate", "dfs", "serve_pts", "double faults per service point"),
    ("return_slice", "return_slice", "returns", "returns sliced"),
    ("return_deep", "return_deep", "returns_depth", "returns landing deep"),
    ("slice_pct", "slice_shots", "rally_shots", "rally shots sliced"),
    ("net_pct", "net_shots", "rally_shots", "rally shots at the net"),
    ("fh_share", "fh_gs", "gs", "groundstrokes hit as forehands"),
    ("long_rally", "long_rallies", "points", "points of 7+ shots"),
    ("gs_winner_rate", "gs_winners", "points", "groundstroke winners per point"),
    ("unforced_rate", "unforced", "points", "unforced errors per point"),
]
FEATURE_NAMES = [f[0] for f in FEATURES]
LABEL = {f[0]: f[3] for f in FEATURES}


def build_rows(con, gender: str) -> pd.DataFrame:
    """One row per (match, player): counts, rates and the match context."""
    acc: dict = defaultdict(lambda: defaultdict(int))
    sql = (
        "SELECT p.match_id, p.svr, p.first_serve, p.second_serve, p.pt_winner "
        "FROM points p JOIN matches m USING (match_id) "
        "WHERE p.svr IN (1,2) AND p.pt_winner IN (1,2) AND m.gender = ?"
    )
    cur = con.execute(sql, [gender])
    while True:
        batch = cur.fetchmany(100_000)
        if not batch:
            break
        for mid, svr, fs, ss, win in batch:
            pt = parse_point(fs, ss, svr, win)
            if not pt.parse_ok:
                continue
            srv, ret = (mid, pt.server), (mid, pt.returner)
            for who in (srv, ret):
                acc[who]["points"] += 1
                if pt.rally_len >= 7:
                    acc[who]["long_rallies"] += 1
            acc[srv]["serve_pts"] += 1
            acc[ret]["return_pts"] += 1
            if win == pt.server:
                acc[srv]["serve_won"] += 1
            else:
                acc[ret]["return_won"] += 1

            if pt.serve_in_play == 1 and pt.shots:
                acc[srv]["serve1_pts"] += 1
                acc[srv][f"serve_{pt.shots[0].direction}"] += 1
            if pt.outcome == "ace":
                acc[srv]["aces"] += 1
            elif pt.outcome == "double_fault":
                acc[srv]["dfs"] += 1
            elif pt.outcome == "winner" and pt.last_hitter:
                last = pt.shots[-1]
                if stroke_kind(last.letter, last.is_serve) in ("drive", "slice"):
                    acc[(mid, pt.last_hitter)]["gs_winners"] += 1
            elif pt.outcome == "unforced_error" and pt.last_hitter:
                acc[(mid, pt.last_hitter)]["unforced"] += 1

            if len(pt.shots) >= 2 and not pt.shots[1].is_serve:
                r = pt.shots[1]
                acc[ret]["returns"] += 1
                if r.letter in "rs":
                    acc[ret]["return_slice"] += 1
                if r.depth:
                    acc[ret]["returns_depth"] += 1
                    if r.depth == "9":
                        acc[ret]["return_deep"] += 1

            for s in pt.shots:
                if s.is_serve:
                    continue
                who = (mid, s.hitter)
                acc[who]["rally_shots"] += 1
                kind = stroke_kind(s.letter, False)
                if kind == "slice":
                    acc[who]["slice_shots"] += 1
                if kind == "net" or "+" in s.modifiers or "-" in s.modifiers:
                    acc[who]["net_shots"] += 1
                if kind in ("drive", "slice"):
                    acc[who]["gs"] += 1
                    if s.side == "FH":
                        acc[who]["fh_gs"] += 1

    meta = con.execute(
        "SELECT match_id, player1, player2, date, year, round, tournament, tier, "
        "surface_clean FROM matches WHERE gender = ? AND NOT is_qualifying",
        [gender],
    ).df().set_index("match_id")
    rows = []
    for (mid, num), c in acc.items():
        if mid not in meta.index:
            continue
        m = meta.loc[mid]
        me, opp = (m.player1, m.player2) if num == 1 else (m.player2, m.player1)
        row = {"match_id": mid, "player": me, "opponent": opp, "date": m.date,
               "year": m.year, "round": m["round"], "tournament": m.tournament,
               "tier": m.tier, "surface": m.surface_clean, "points": c["points"]}
        for name, num_c, den_c, _ in FEATURES:
            den = c[den_c]
            row[name] = c[num_c] / den if den else float("nan")
            row[f"{name}__n"] = den
        rows.append(row)
    df = pd.DataFrame(rows)
    df["gender"] = gender
    return df
