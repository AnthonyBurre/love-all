"""Era profiles that control for who and what got charted.

Volunteers choose which matches to chart, and that choice changes over the decades: before
2010 the corpus is mostly late-round slam matches between a handful of stars, charted by a
handful of people. Taken raw, a decade's average is partly a portrait of whoever the
charters liked watching. Three controls:

- **Player cap.** No player contributes more than ``CAP`` points to a period. Uncapped,
  Federer, Nadal and Djokovic are a third of 2005-14; Graf alone is a fifth of 1985-94.
- **Fixed mix of surface and stage.** Rates are taken per cell (surface x early/late
  round), then recombined with the same cell weights in every period, so a period isn't
  "more serve-and-volley" because it charted more Wimbledon.
- **Players are the bootstrap unit.** A period's uncertainty comes from resampling its
  players, so a period built on twelve players gets the wide interval it deserves.
"""

import numpy as np
import pandas as pd
from features import FEATURES, POINT_TYPES

CAP = 3000            # points per player per period
LATE = {"QF", "SF", "F"}
SURFACES = ("Hard", "Clay", "Grass")
FIRST_BIN = {"M": 1980, "W": 1985}   # everything earlier folds into this bin
B = 200                              # bootstrap replicates


def period_of(year: int, gender: str) -> int:
    return max(FIRST_BIN[gender], min(2025, year // 5 * 5))


def period_label(p: int, gender: str) -> str:
    if p == FIRST_BIN[gender]:
        return f"–{p + 4}"
    return "2025–26" if p == 2025 else f"{p}–{str(p + 4)[2:]}"


def prepare(df: pd.DataFrame, gender: str) -> pd.DataFrame:
    d = df[(df.gender == gender) & df.surface.isin(SURFACES)].copy()
    d["per"] = [period_of(y, gender) for y in d.year]
    d["cell"] = d.surface + "/" + np.where(d["round"].isin(LATE), "late", "early")
    return d


def _num_den():
    names = list(FEATURES) + list(POINT_TYPES) + ["rally_len"]
    num = [FEATURES[f][0] for f in FEATURES] + list(POINT_TYPES) + ["rally_sum"]
    den = [FEATURES[f][1] for f in FEATURES] + ["points"] * (len(POINT_TYPES) + 1)
    return names, num, den


NAMES, _NUM, _DEN = _num_den()


class Period:
    """One period's counts as an array [player, cell, count] with the player cap applied."""

    def __init__(self, x: pd.DataFrame, cells: list, cap: "int | None" = CAP):
        self.players = sorted(x.player.unique())
        cols = sorted(set(_NUM) | set(_DEN))
        self.col = {c: i for i, c in enumerate(cols)}
        pi = {p: i for i, p in enumerate(self.players)}
        ci = {c: i for i, c in enumerate(cells)}
        X = np.zeros((len(self.players), len(cells), len(cols)))
        np.add.at(X, (x.player.map(pi).to_numpy(), x.cell.map(ci).to_numpy()),
                  x[cols].to_numpy(float))
        if cap:
            tot = X[:, :, self.col["points"]].sum(1)
            X *= np.minimum(1.0, cap / np.maximum(tot, 1))[:, None, None]
        self.X = X
        self.n = np.array([self.col[c] for c in _NUM])
        self.d = np.array([self.col[c] for c in _DEN])

    def profile(self, ref: np.ndarray, w: "np.ndarray | None" = None) -> np.ndarray:
        S = self.X.sum(0) if w is None else np.einsum("p,pck->ck", w, self.X)
        num, den = S[:, self.n], S[:, self.d]
        ok = den > 0
        rate = np.where(ok, num / np.where(ok, den, 1), 0.0)
        wt = ref[:, None] * ok
        return (wt * rate).sum(0) / np.maximum(wt.sum(0), 1e-12)

    def boot(self, ref, rng, b=B) -> np.ndarray:
        P = len(self.players)
        W = rng.multinomial(P, np.full(P, 1 / P), size=b).astype(float)
        return np.array([self.profile(ref, w) for w in W])


def profiles(d: pd.DataFrame, cap=CAP, by=None, seed=0, boot=True):
    """Adjusted profile per period (and per ``by`` group): mean, bootstrap replicates."""
    cells = sorted(d.cell.unique())
    pts = d.groupby("cell").points.sum().reindex(cells).to_numpy(float)
    ref = pts / pts.sum()
    rng = np.random.default_rng(seed)
    keys = ["per"] + ([by] if by else [])
    out = {}
    for k, x in d.groupby(keys):
        k = k if by else k[0]
        P = Period(x, cells, cap)
        out[k] = (P.profile(ref), P.boot(ref, rng) if boot else None, len(P.players))
    return out


def player_spread(d: pd.DataFrame, min_points=2000) -> np.ndarray:
    """Between-player SD of every profile column: the unit distances are reported in."""
    g = d.groupby("player")[sorted(set(_NUM) | set(_DEN))].sum()
    g = g[g.points >= min_points]
    R = np.column_stack([g[n] / g[dn].clip(lower=1) for n, dn in zip(_NUM, _DEN)])
    sd = R.std(0)
    return np.where(sd > 0, sd, 1.0)
