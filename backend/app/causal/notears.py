"""Linear NOTEARS (Zheng et al. 2018) with numpy and scipy.

Minimise  1/(2n) ||X - X W||^2 + lambda1 ||W||_1   subject to  h(W) = trace(exp(W * W)) - d = 0
with an augmented Lagrangian. W[i, j] is the weight of the edge i -> j. The L1 term is handled by
splitting W = P - N with P, N >= 0 so L-BFGS-B sees a smooth problem. Domain priors are hard masks:
a forbidden entry (and the diagonal) is bounded to exactly zero, so it can never appear.

The loss only needs the covariance of X, so the cost does not grow with the number of rows and a
bootstrap of a few hundred resamples is cheap. Everything is deterministic for a given seed.

A directed acyclic graph learned this way is a plausible directional structure under a linear model
and the stated priors. It is not proof of causation (T17).
"""

from dataclasses import dataclass

import numpy as np
from scipy.linalg import expm
from scipy.optimize import minimize

LAMBDA1 = 0.02
THRESHOLD = 0.3
H_TOL = 1e-8
RHO_MAX = 1e16
MAX_OUTER = 100


def acyclicity(w: np.ndarray) -> float:
    """h(W): zero exactly when the weighted graph has no directed cycle."""
    return float(np.trace(expm(w * w)) - w.shape[0])


def standardise(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=float)
    std = x.std(axis=0)
    return (x - x.mean(axis=0)) / np.where(std > 1e-9, std, 1.0)


def allowed_mask(d: int, forbidden: list[tuple[int, int]]) -> np.ndarray:
    mask = ~np.eye(d, dtype=bool)
    for i, j in forbidden:
        mask[i, j] = False
    return mask


def solve(cov: np.ndarray, mask: np.ndarray, *, lambda1: float = LAMBDA1) -> np.ndarray:
    """Raw (unthresholded) weights from the covariance X'X/n of centred data."""
    d = cov.shape[0]
    eye = np.eye(d)
    bounds = [(0.0, None) if mask[i, j] else (0.0, 0.0) for i in range(d) for j in range(d)] * 2
    z = np.zeros(2 * d * d)
    rho, alpha, h = 1.0, 0.0, np.inf

    def weights(v: np.ndarray) -> np.ndarray:
        return (v[: d * d] - v[d * d :]).reshape(d, d)

    def objective(v: np.ndarray, rho: float, alpha: float):
        w = weights(v)
        r = eye - w
        loss = 0.5 * np.sum(r * (cov @ r))
        g_loss = -cov @ r
        # a line-search trial far outside the feasible region can overflow expm; the resulting
        # non-finite objective is what makes L-BFGS-B back off, so only the warning is silenced
        with np.errstate(over="ignore", invalid="ignore"):
            e = expm(w * w)
            h_val = np.trace(e) - d
            g = g_loss + (rho * h_val + alpha) * (e.T * w * 2)
            obj = loss + 0.5 * rho * h_val * h_val + alpha * h_val + lambda1 * v.sum()
        grad = np.concatenate([(g + lambda1).ravel(), (-g + lambda1).ravel()])
        return obj, grad

    for _ in range(MAX_OUTER):
        while True:
            res = minimize(
                objective, z, args=(rho, alpha), method="L-BFGS-B", jac=True, bounds=bounds
            )
            h_new = acyclicity(weights(res.x))
            if h_new > 0.25 * h and rho < RHO_MAX:
                rho *= 10
            else:
                break
        z, h = res.x, h_new
        alpha += rho * h
        if h <= H_TOL or rho >= RHO_MAX:
            break
    return weights(z)


def has_cycle(adj: np.ndarray) -> bool:
    adj = np.asarray(adj) != 0
    alive = np.ones(adj.shape[0], dtype=bool)
    while alive.any():
        sinks = alive & ~(adj[:, alive].any(axis=1))
        if not sinks.any():
            return True
        alive &= ~sinks
    return False


def enforce_dag(w: np.ndarray, priority: np.ndarray | None = None) -> np.ndarray:
    """Drop the weakest edges until the graph is acyclic (thresholding rarely leaves a cycle)."""
    w = w.copy()
    score = np.abs(w) if priority is None else priority
    while has_cycle(w):
        idx = np.argwhere(w != 0)
        i, j = min(idx, key=lambda p: (score[p[0], p[1]], abs(w[p[0], p[1]])))
        w[i, j] = 0.0
    return w


def notears_linear(
    x: np.ndarray,
    *,
    forbidden: list[tuple[int, int]] | None = None,
    lambda1: float = LAMBDA1,
    threshold: float = THRESHOLD,
) -> np.ndarray:
    """Thresholded acyclic weight matrix for data `x` (rows, variables). `x` is used as given
    apart from centring; standardise first when the variables have different units."""
    x = np.asarray(x, dtype=float)
    x = x - x.mean(axis=0)
    w = solve(x.T @ x / len(x), allowed_mask(x.shape[1], forbidden or []), lambda1=lambda1)
    w[np.abs(w) < threshold] = 0.0
    return enforce_dag(w)


@dataclass
class Stability:
    weights: np.ndarray  # thresholded estimate on all rows
    frequency: np.ndarray  # share of bootstrap resamples in which each edge appears


def bootstrap(
    x: np.ndarray,
    *,
    forbidden: list[tuple[int, int]] | None = None,
    n_boot: int = 200,
    seed: int = 42,
    lambda1: float = LAMBDA1,
    threshold: float = THRESHOLD,
) -> Stability:
    x = np.asarray(x, dtype=float)
    rng = np.random.default_rng(seed)
    kw = {"forbidden": forbidden, "lambda1": lambda1, "threshold": threshold}
    full = notears_linear(x, **kw)
    counts = np.zeros_like(full)
    for _ in range(n_boot):
        counts += notears_linear(x[rng.integers(0, len(x), len(x))], **kw) != 0
    return Stability(full, counts / max(n_boot, 1))


def structural_hamming_distance(a: np.ndarray, b: np.ndarray) -> int:
    """Missing, extra and reversed edges between two directed graphs (a reversal counts once)."""
    a, b = np.asarray(a) != 0, np.asarray(b) != 0
    d = a.shape[0]
    return sum(
        int((a[i, j], a[j, i]) != (b[i, j], b[j, i])) for i in range(d) for j in range(i + 1, d)
    )
