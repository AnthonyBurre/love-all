"""Tests for the optional player_eras layer.

Unit cases pin the chronological splitter; the integration test (skips without a DB)
checks the materialized mapping is deterministic and structurally sound — eras are
contiguous, non-overlapping year ranges and split eras clear the size floor.
"""

import pytest

from match_charting_project.analysis.career_eras import (
    MIN_ERA,
    compute_player_eras,
    era_points,
    greedy_k,
)
from match_charting_project.paths import DB_PATH


def _player(counts):
    years = sorted(counts)
    return {"years": years, "cnt": counts, "total": sum(counts.values())}


def test_greedy_k_splits_into_balanced_contiguous_eras():
    P = _player({2010: 1000, 2011: 1000, 2012: 1000, 2013: 1000})
    eras = greedy_k(P, 2)
    assert eras == [[2010, 2011], [2012, 2013]]
    assert era_points(P, eras[0]) == era_points(P, eras[1]) == 2000


def test_greedy_k_single_year_cannot_split():
    P = _player({2015: 6000})
    assert greedy_k(P, 2) == [[2015]]   # one era — caller treats this as unsplittable


@pytest.mark.skipif(not DB_PATH.exists(), reason="no duckdb database built")
def test_player_eras_deterministic_and_well_formed():
    import duckdb

    con = duckdb.connect(str(DB_PATH), read_only=True)
    a = compute_player_eras(con)
    b = compute_player_eras(con)
    con.close()

    assert a.equals(b)                                   # seeded per player -> reproducible
    assert {"player", "gender", "era", "year_start", "year_end", "evolved"} <= set(a.columns)

    for (_player, _g), grp in a.groupby(["player", "gender"]):
        grp = grp.sort_values("era")
        assert list(grp["era"]) == list(range(len(grp)))             # eras 0..n-1
        starts, ends = grp["year_start"].tolist(), grp["year_end"].tolist()
        for i in range(1, len(grp)):
            assert starts[i] > ends[i - 1]                           # contiguous, disjoint
        if len(grp) > 1:                                             # a split career
            assert grp["evolved"].all()
            assert (grp["n_eras"] == len(grp)).all()
            assert (grp["n_points"] >= MIN_ERA).all()                # both eras usable


def test_fingerprint_sums_matches_by_year_and_honours_repeats():
    from match_charting_project.analysis.career_eras import fingerprint

    matches = {"a": {"points": 100, "rlen": 400}, "b": {"points": 50, "rlen": 150},
               "c": {"points": 80, "rlen": 320}}
    year_of = {"a": 2010, "b": 2010, "c": 2012}
    P = fingerprint(matches, year_of)
    assert P["years"] == [2010, 2012]
    assert P["cnt"] == {2010: 150, 2012: 80} and P["total"] == 230
    assert abs(P["vec"][2010][7] - 550 / 150) < 1e-9          # avg_rally_len
    Q = fingerprint(matches, year_of, picks=["a", "a", "c"])   # a bootstrap draw
    assert Q["cnt"] == {2010: 200, 2012: 80}


def test_era_summary_names_the_biggest_shifts():
    import numpy as np

    from match_charting_project.site.build_eras import _summary

    z = np.zeros(10)
    z[3], z[2] = -1.4, 0.6          # df_rate down, ace_rate up
    assert _summary(z) == "Fewer double faults, more aces"
    assert _summary(np.zeros(10)) == "A broad, small shift"
