"""Decode every charted point into anonymous counts: one row per (match, side).

The question is how the *sport* changed, so a row carries what was played, not who is good.
Player, charter, surface and round ride along as metadata, used only to control for who and
what got charted.

Every rate has its own charted denominator (a direction share is over strokes with a charted
direction), so charter thoroughness isn't read as a change in tennis. Forced and unforced
errors are never separated: that call is the charter's judgement and could drift with who
is charting.
"""

import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from match_charting_project.shots.notation import parse_point, serve_dir, stroke_kind  # noqa: E402

# feature -> (numerator, denominator, plain-English label)
FEATURES = {
    "sv_wide": ("sv_4", "sv_dir", "1st serve wide"),
    "sv_body": ("sv_5", "sv_dir", "1st serve body"),
    "first_in": ("first_in", "serve_pts", "1st serve in"),
    "double_fault": ("df", "serve_pts", "double faults"),
    "unreturned": ("unret", "serve_in", "serve not returned"),
    "serve_volley": ("snv", "ret_in", "serve-and-volley"),
    "plus1_fh": ("p1_fh", "p1_gs", "forehand as 3rd shot"),
    "ret_slice": ("ret_slice", "ret_typed", "sliced returns"),
    "ret_deep": ("ret_deep", "ret_depth", "deep returns"),
    "rally_slice": ("slice", "gs", "slice in rallies"),
    "forehand": ("fh", "gs", "forehand share"),
    "runaround": ("runaround", "bh_corner", "run-around forehand"),
    "down_line": ("dtl", "corner_reply", "down-the-line replies"),
    "middle": ("mid", "dir", "through the middle"),
    "net": ("net", "strokes", "strokes at the net"),
    "drop": ("drop", "strokes", "drop shots"),
    "winner": ("win", "strokes", "winners per stroke"),
    "stroke_error": ("err", "strokes", "errors per stroke"),
}

# Mutually exclusive point types, assigned in this order.
POINT_TYPES = {
    "t_df": "double fault",
    "t_unret": "serve not returned",
    "t_snv": "serve-and-volley",
    "t_net": "other net point",
    "t_drop": "drop-shot point",
    "t_short": "baseline, 4 shots or fewer",
    "t_mid": "baseline, 5 to 8 shots",
    "t_long": "baseline, 9 shots or more",
}

COUNTS = sorted({c for n, d, _ in FEATURES.values() for c in (n, d)} | set(POINT_TYPES)
                | {"points", "rally_sum"})
META = ["match_id", "player", "opponent", "hand", "gender", "year", "surface", "tier",
        "round", "charted_by"]

_SQL = """
SELECT p.match_id, p.svr, p.first_serve, p.second_serve, p.pt_winner,
       m.player1_hand, m.player2_hand
FROM points p JOIN matches m USING (match_id)
WHERE p.svr IN (1, 2) AND p.pt_winner IN (1, 2) AND m.year IS NOT NULL
"""


def point_type(pt, snv: bool, returned: bool) -> str:
    if pt.outcome == "double_fault":
        return "t_df"
    if not returned:
        return "t_unret"
    if snv:
        return "t_snv"
    kinds = [stroke_kind(s.letter, False) for s in pt.shots[1:]]
    if "net" in kinds:
        return "t_net"
    if "drop" in kinds:
        return "t_drop"
    return "t_short" if pt.rally_len <= 4 else "t_mid" if pt.rally_len <= 8 else "t_long"


def count_point(pt, first_serve, hands, acc) -> None:
    """Add one decoded point to both sides' counters. ``acc`` maps side (1/2) -> Counter."""
    s, r = acc[pt.server], acc[pt.returner]
    shots = pt.shots
    s["points"] += 1
    s["serve_pts"] += 1
    s["rally_sum"] += pt.rally_len
    s["first_in"] += pt.serve_in_play == 1
    d = serve_dir(first_serve)
    if d in ("4", "5", "6"):
        s["sv_dir"] += 1
        s["sv_" + d] += 1

    returned = len(shots) >= 2 and shots[1].terminal not in ("#", "@") and not shots[1].error_loc
    snv = returned and ("+" in shots[0].modifiers or (
        len(shots) >= 3 and stroke_kind(shots[2].letter, False) == "net"))
    s[point_type(pt, snv, returned)] += 1
    if pt.outcome == "double_fault":
        s["df"] += 1
    else:
        s["serve_in"] += 1
        s["unret"] += not returned
    if returned:
        s["ret_in"] += 1
        s["snv"] += snv
        if shots[1].depth:
            r["ret_depth"] += 1
            r["ret_deep"] += shots[1].depth == "9"
    if len(shots) >= 2 and shots[1].side:
        r["ret_typed"] += 1
        r["ret_slice"] += stroke_kind(shots[1].letter, False) == "slice"

    # Strokes 3 onward: the return has its own features above.
    for prev, sh in zip(shots[1:], shots[2:]):
        a = acc[sh.hitter]
        kind = stroke_kind(sh.letter, False)
        a["strokes"] += 1
        a["net"] += kind == "net"
        a["drop"] += kind == "drop"
        a["win"] += sh.terminal == "*"
        a["err"] += sh.terminal in ("#", "@")
        if sh.direction:
            a["dir"] += 1
            a["mid"] += sh.direction == "2"
        if kind not in ("drive", "slice"):
            continue
        fh = sh.side == "FH"
        a["gs"] += 1
        a["fh"] += fh
        a["slice"] += kind == "slice"
        if sh.idx == 3:
            a["p1_gs"] += 1
            a["p1_fh"] += fh
        # Same code back = crosscourt, mirrored code = down the line (court_response README).
        if prev.direction in ("1", "3"):
            if sh.direction in ("1", "3"):
                a["corner_reply"] += 1
                a["dtl"] += sh.direction != prev.direction
            hand = hands[sh.hitter]
            if hand in ("R", "L") and prev.direction == ("3" if hand == "R" else "1"):
                a["bh_corner"] += 1
                a["runaround"] += fh


def _count_chunk(rows) -> list:
    out: dict = {}
    for mid, svr, fs, ss, win, h1, h2 in rows:
        pt = parse_point(fs, ss, svr, win)
        if not pt.parse_ok:
            continue
        acc = out.setdefault(mid, {1: Counter(), 2: Counter()})
        count_point(pt, fs, {1: h1, 2: h2}, acc)
    return [(mid, side, *(c[k] for k in COUNTS)) for mid, a in out.items() for side, c in a.items()]


def build_performances(con, workers: int = 4) -> pd.DataFrame:
    rows = con.execute(_SQL).fetchall()
    rows.sort(key=lambda r: r[0])
    # Cut only on match boundaries, so no match is split between workers.
    cuts, step = [0], len(rows) // (workers * 4) + 1
    while cuts[-1] < len(rows):
        j = min(cuts[-1] + step, len(rows))
        while j < len(rows) and rows[j][0] == rows[j - 1][0]:
            j += 1
        cuts.append(j)
    with Pool(workers) as pool:
        parts = pool.map(_count_chunk, [rows[a:b] for a, b in zip(cuts, cuts[1:])])
    df = pd.DataFrame([r for p in parts for r in p], columns=["match_id", "side", *COUNTS])
    m = con.execute("SELECT match_id, player1, player2, player1_hand, player2_hand, gender, "
                    "year, surface_clean AS surface, tier, round, charted_by FROM matches").df()
    df = df.merge(m, on="match_id")
    one = df["side"] == 1
    df["player"] = np.where(one, df.player1, df.player2)
    df["opponent"] = np.where(one, df.player2, df.player1)
    df["hand"] = np.where(one, df.player1_hand, df.player2_hand)
    df["year"] = df["year"].astype(int)
    df["surface"] = df["surface"].astype(object).where(df["surface"].notna(), "Unknown")
    return df[META + COUNTS]
