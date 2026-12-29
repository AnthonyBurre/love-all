"""Does the change between periods look like a tree, a line, or something else?

A phylogeny assumes lineages that split and then evolve apart. Applied to periods of one
sport, any distance matrix can be forced into a tree, so the question is what the tree
would be claiming. Three checks:

- **Is it a line?** If one axis (PC1) orders the periods chronologically and carries most of
  the variance, the tree is a single trunk and its "branches" are noise around it.
- **Is the drift directional?** Straightness = distance first-to-last / summed steps.
  1 is a straight walk; near 0 is wandering back and forth.
- **Do candidate lineages split?** Surfaces and tours are the only things in the data that
  could be separate lineages. If clay and grass tennis drift apart over time, that's
  branching; if they converge, it's the opposite of a tree.
"""

import numpy as np


def dist(A: np.ndarray) -> np.ndarray:
    return np.sqrt(((A[:, None, :] - A[None, :, :]) ** 2).sum(-1))


def pca(A: np.ndarray):
    Z = A - A.mean(0)
    U, s, Vt = np.linalg.svd(Z, full_matrices=False)
    return U * s, s ** 2 / (s ** 2).sum(), Vt


def spearman(a, b) -> float:
    ra, rb = np.argsort(np.argsort(a)), np.argsort(np.argsort(b))
    return float(np.corrcoef(ra, rb)[0, 1])


def straightness(A: np.ndarray) -> float:
    steps = np.linalg.norm(np.diff(A, axis=0), axis=1).sum()
    return float(np.linalg.norm(A[-1] - A[0]) / steps)


def neighbor_joining(D: np.ndarray, names: list) -> str:
    """Classic NJ; returns the unrooted tree in Newick (branch lengths to 2 dp)."""
    D = D.astype(float).copy()
    nodes = list(names)
    while len(nodes) > 3:
        n = len(nodes)
        r = D.sum(1)
        Q = (n - 2) * D - r[:, None] - r[None, :]
        np.fill_diagonal(Q, np.inf)
        i, j = np.unravel_index(np.argmin(Q), Q.shape)
        li = 0.5 * D[i, j] + (r[i] - r[j]) / (2 * (n - 2))
        lj = D[i, j] - li
        new = f"({nodes[i]}:{max(li, 0):.2f},{nodes[j]}:{max(lj, 0):.2f})"
        du = 0.5 * (D[i] + D[j] - D[i, j])
        keep = [k for k in range(n) if k not in (i, j)]
        D = np.vstack([np.column_stack([D[np.ix_(keep, keep)], du[keep]]),
                       np.append(du[keep], 0.0)])
        nodes = [nodes[k] for k in keep] + [new]
    a, b, c = nodes
    x = 0.5 * (D[0, 1] + D[0, 2] - D[1, 2])
    y = D[0, 1] - x
    z = D[0, 2] - x
    return f"({a}:{max(x, 0):.2f},{b}:{max(y, 0):.2f},{c}:{max(z, 0):.2f});"


def chain_fit(D: np.ndarray) -> float:
    """Share of the off-diagonal distance a time-ordered chain reproduces.

    The chain distance between periods i<j is the sum of the adjacent steps between them.
    For a straight walk it equals the direct distance; detours make it larger. Reported as
    mean(direct / chain) over pairs: 1 means every period sits on one straight path.
    """
    n = len(D)
    steps = np.array([D[k, k + 1] for k in range(n - 1)])
    ratios = [D[i, j] / steps[i:j].sum() for i in range(n) for j in range(i + 2, n)]
    return float(np.mean(ratios)) if ratios else 1.0
