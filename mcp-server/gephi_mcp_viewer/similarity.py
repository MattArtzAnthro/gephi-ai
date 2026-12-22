"""Similarity (embedding-based) layout: positions from a spectral embedding, not springs.

Nodes are embedded with spectral eigenmaps of the normalized graph Laplacian,
then projected to 2D. Laplacian eigenmaps place closely linked nodes together,
so proximity means "structurally close", which overlaps heavily with the
proximity-means-connected reading of force-directed layouts. It is not a role
embedding: nodes with the same role in distant parts of the graph are not
brought together. A graph in several pieces is laid out one piece at a time and
the pieces packed in rows, largest first.

The role basis instead places nodes by role features on the unweighted graph
(edge weights are ignored), across pieces.

Reproducible by construction. All the work is done on the nodes in sorted id
order with edges in sorted order, and the iterative eigensolver starts from a
vector hashed from the node ids, so the same graph gives the same positions in
every run and every process, in whatever order its nodes and edges arrive. What
ids cannot settle is a repeated eigenvalue (a ring, a star, a grid): its
eigenvectors are any basis of a whole eigenspace, so the basis used, and with it
the turn of the drawing, follows the node ids. Renaming the nodes of such a
graph can turn or reshape the drawing; reordering them cannot.

A piece is solved by its shape: densely up to DENSE_LIMIT nodes; above that by
shift-invert when it has hanging trees and chains (they are eliminated exactly
and only the core that is left is solved) or is a narrow band (banded factor),
and by Lanczos otherwise. Each of these returns true eigenvectors. Each also
has a fixed allowance of work; a piece that exhausts it gets approximate
vectors from a fixed number of block iterations, and a note says so.

Dependency policy: the base path needs only numpy + scipy. If scikit-learn or
umap-learn happen to be installed they are used opportunistically for nicer
projections; they are never required.
"""

from __future__ import annotations

import hashlib
import warnings
from typing import Any

import numpy as np


def _closeness(edge: dict) -> float:
    """How strongly a tie draws its ends together: its weight, 1 when it has none.

    parse_gexf keeps the weight under "size". The embedding takes square roots of sums of
    weights, so a negative or infinite one has no place in it.
    """
    weight = edge.get("weight", edge.get("size"))
    value = 1.0 if weight is None else float(weight)
    if not 0 <= value < np.inf:
        raise ValueError(
            f"the spectral basis needs weights of zero or more, and the tie from "
            f"{edge['source']!r} to {edge['target']!r} weighs {value:g}; basis=\"role\" ignores weights")
    return value


def _adjacency(graph: dict, weighted: bool = True) -> tuple[list[str], Any]:
    """Node ids in sorted order and the symmetric adjacency matrix over them.

    Weighted, a tie counts by its weight, and one of weight 0 is no tie. Otherwise each counts 1.

    Everything downstream works in this order, with parallel edges summed in a fixed order,
    so the order nodes and edges arrive in cannot reach the result.
    """
    # scipy ships no type information; the matrix is a scipy.sparse csr_matrix.
    import scipy.sparse as sp

    ids = sorted({n["key"] for n in graph["nodes"]})
    idx = {k: i for i, k in enumerate(ids)}
    n = len(ids)
    lo: list[int] = []
    hi: list[int] = []
    vals: list[float] = []
    for e in graph["edges"]:
        s, t = idx.get(e["source"]), idx.get(e["target"])
        if s is None or t is None or s == t:
            continue
        value = _closeness(e) if weighted else 1.0
        if value == 0:
            continue
        lo.append(min(s, t))
        hi.append(max(s, t))
        vals.append(value)
    order = np.lexsort((vals, hi, lo))
    upper = sp.csr_matrix(
        (np.asarray(vals, dtype=float)[order],
         (np.asarray(lo, dtype=np.int64)[order], np.asarray(hi, dtype=np.int64)[order])),
        shape=(n, n))
    return ids, (upper + upper.T).tocsr()


# A piece up to this many nodes is solved densely (exact, and quick at this size).
DENSE_LIMIT = 1500
# Hanging trees and chains are what crowd the small eigenvalues together and make Lanczos
# crawl, and they cost nothing to eliminate exactly. A piece with at least 1/PEEL_SHARE of its
# nodes in them is solved by shift-invert on what is left (the core).
PEEL_SHARE = 10
# A core up to this size is factorized; a larger one is solved by conjugate gradients, with
# this many iterations allowed per solve (a well-knit core needs a few dozen).
DIRECT_CORE_LIMIT = 2000
CG_ITERATIONS = 200
# The other shape that factorizes cheaply is a band: a ring lattice, a mesh. A piece counts as
# one when, in reverse Cuthill-McKee order, its bandwidth is at most 1/BAND_SHARE of its nodes
# (which rules out well-knit graphs, where Lanczos is the quick one) and the banded factor,
# bandwidth times nodes, fits in BAND_STORAGE_LIMIT numbers (128 MB).
BAND_SHARE = 8
BAND_STORAGE_LIMIT = 16_000_000
# Lanczos restarts before a piece counts as not converging. Well-knit graphs need a few dozen.
LANCZOS_RESTARTS = 120
# Block iterations of the last resort, which returns the best vectors it has when they run out.
APPROXIMATE_ITERATIONS = 150
_TOLERANCE = 1e-10
_CG_TOLERANCE = 1e-12
_SHIFT = -1e-6


class _NotConvergedError(Exception):
    """An exact solver ran out of its allowance on this piece."""


def _start_vector(ids: list[str], salt: int = 0) -> np.ndarray:
    """One number in [-0.5, 0.5) per node, from a stable hash of its id.

    An iterative eigensolver needs a start vector, and a random one gives a different layout
    on every run. This one belongs to the nodes, not to their order or to the process (Python's
    own hash() is salted per process), so the same graph always starts the same way. Each salt
    gives another such vector.
    """
    key = salt.to_bytes(2, "little")
    digest = b"".join(hashlib.blake2b(str(k).encode(), digest_size=8, salt=key).digest()
                      for k in ids)
    return np.frombuffer(digest, dtype="<u8") / 2.0**64 - 0.5


def _eigsh(*args: Any, **kwargs: Any) -> tuple[np.ndarray, np.ndarray]:
    """scipy's eigsh with its own restarts seeded.

    When the start vector runs out (a graph with only a few distinct eigenvalues, such as a
    star), ARPACK draws a new one itself.
    """
    import scipy.sparse.linalg as spl

    try:
        return spl.eigsh(*args, rng=np.random.default_rng(0), **kwargs)
    except spl.ArpackNoConvergence as e:
        raise _NotConvergedError from e


def _largest(op, k: int, ids: list[str], width: float,
             restarts: int | None) -> tuple[np.ndarray, np.ndarray]:
    """The k largest eigenpairs of a symmetric operator, repeated eigenvalues included.

    Lanczos from one start vector finds one eigenvector per distinct eigenvalue, so on a
    symmetric graph (a ring, a grid) it returns the right vectors for the wrong eigenvalues:
    the second copy of each repeated one is missing. So after the first solve the found
    vectors are pushed out of the way (lowered by width, more than the operator's whole
    spectrum) and the largest of what is left is looked for from a fresh start vector. If it
    beats the smallest one kept, it replaces it; when it does not, nothing was missed.
    """
    import scipy.sparse.linalg as spl

    n = op.shape[0]
    settings = {"which": "LA", "tol": _TOLERANCE, "maxiter": restarts}
    w, v = _eigsh(op, k=k, v0=_start_vector(ids), ncv=min(n, max(40, 2 * k + 3)), **settings)
    for salt in range(1, k + 1):
        def rest(x: np.ndarray, v: np.ndarray = v) -> np.ndarray:
            return op @ x - v @ (width * (v.T @ x))

        v0 = _start_vector(ids, salt)
        w1, v1 = _eigsh(spl.LinearOperator((n, n), matvec=rest, dtype=float), k=1,
                        v0=v0 - v @ (v.T @ v0), ncv=min(n, 40), **settings)
        low = int(np.argmin(w))
        if w1[0] <= w[low] + 1e-8 * max(1.0, float(np.abs(w).max())):
            break
        w[low], v[:, low] = w1[0], v1[:, 0]
    return w, v


def _lanczos(N, k: int, ids: list[str], restarts: int | None) -> tuple[np.ndarray, np.ndarray]:
    """The k largest eigenpairs of N = D^-1/2 A D^-1/2, the smallest of L = I - N.

    Asking for the largest end of N lets Lanczos run without factorizing anything.
    """
    w, v = _largest(N, k, ids, 3.0, restarts)
    return 1.0 - w, v


def _inverse_eigenpairs(solve: Any, n: int, k: int,
                        ids: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """The k smallest eigenpairs of L, given a solver for (L - shift I) x = b.

    They are the largest of (L - shift I)^-1, and far better separated there, which is why
    shift-invert converges in a few steps where plain Lanczos crawls.
    """
    import scipy.sparse.linalg as spl

    inverse = spl.LinearOperator((n, n), matvec=solve, dtype=float)
    w, v = _largest(inverse, k, ids, 1.0 - 1.0 / _SHIFT, LANCZOS_RESTARTS)
    return _SHIFT + 1.0 / w, v


def _peel(N) -> np.ndarray:
    """Which nodes of a connected piece can be eliminated exactly at no cost, as a mask.

    Hanging trees (leaves stripped until none remain), then every node left with two
    neighbours: the chains between the nodes that stay. What stays, the core, has three or
    more neighbours per node. Each eliminated part touches the core through at most two ties.
    A tree or a single ring would leave no core at all, so one node is kept.
    """
    indptr, indices = N.indptr.tolist(), N.indices.tolist()
    degree = [b - a for a, b in zip(indptr, indptr[1:])]
    gone = [False] * len(degree)
    stack = [i for i, d in enumerate(degree) if d == 1]
    while stack:
        i = stack.pop()
        if degree[i] != 1:
            continue
        gone[i] = True
        for j in indices[indptr[i]:indptr[i + 1]]:
            if not gone[j]:
                degree[j] -= 1
                if degree[j] == 1:
                    stack.append(j)
    peeled = np.array(gone) | (np.array(degree) == 2)
    if peeled.all():
        peeled[np.flatnonzero(~np.array(gone))[0]] = False
    return peeled


def _peeled_shift_invert(N, k: int, ids: list[str],
                         peeled: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The k smallest eigenpairs of L = I - N by shift-invert, eliminating the peeled nodes.

    Solving (L - shift I) x = b is done in blocks. The peeled block is a forest, which
    factorizes with no fill. Eliminating it leaves the Schur complement on the core: the core's
    own block, plus one term for each pair of ties by which a peeled part touches the core (a
    chain between two core nodes becomes a single weak tie). That is solved by factorization
    when the core is small and by conjugate gradients otherwise. Nothing is approximated: the
    eigenvectors are those of the whole piece.
    """
    import scipy.sparse as sp
    import scipy.sparse.linalg as spl
    from scipy.sparse.csgraph import connected_components

    n = N.shape[0]
    out, core = np.flatnonzero(peeled), np.flatnonzero(~peeled)
    K = ((1.0 - _SHIFT) * sp.identity(n, format="csr") - N).tocsr()
    forest_matrix = K[out][:, out].tocsc()
    forest = spl.splu(forest_matrix, permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0,
                      options={"SymmetricMode": True})
    ties = K[out][:, core].tocsr()
    # One column of right-hand sides per tie a part has with the core (at most two).
    tie = ties.tocoo()
    part = connected_components(forest_matrix, directed=False)[1][tie.row]
    order = np.lexsort((tie.col, tie.row, part))
    row, col, value, part = tie.row[order], tie.col[order], tie.data[order], part[order]
    first = np.flatnonzero(np.r_[True, part[1:] != part[:-1]])
    count = np.diff(np.r_[first, len(part)])
    first, count = np.repeat(first, count), np.repeat(count, count)
    slot = np.arange(len(part)) - first
    response = np.zeros((len(out), int(count.max())))
    response[row, slot] = value
    response = forest.solve(response)
    terms = [(col[count > j], col[first[count > j] + j], -value[count > j] * response[row[count > j], j])
             for j in range(response.shape[1])]
    correction = sp.coo_matrix(
        (np.concatenate([t[2] for t in terms]),
         (np.concatenate([t[0] for t in terms]), np.concatenate([t[1] for t in terms]))),
        shape=(len(core), len(core)))
    schur = (K[core][:, core] + correction).tocsr()
    schur = ((schur + schur.T) * 0.5).tocsc()
    if len(core) <= DIRECT_CORE_LIMIT:
        core_solve = spl.splu(schur, permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0,
                              options={"SymmetricMode": True}).solve
    else:
        # By row: conjugate gradients spends its time multiplying by this matrix, and that is
        # quicker than by column. The matrix is symmetric, so the products are the same.
        by_row = schur.tocsr()

        def core_solve(b: np.ndarray) -> np.ndarray:
            x, stopped = spl.cg(by_row, b, rtol=_CG_TOLERANCE, atol=0.0, maxiter=CG_ITERATIONS)
            if stopped:
                raise _NotConvergedError
            return x

    def solve(b: np.ndarray) -> np.ndarray:
        x = np.empty(n)
        hanging = forest.solve(b[out])
        x[core] = core_solve(b[core] - ties.T @ hanging)
        x[out] = hanging - forest.solve(ties @ x[core])
        return x

    return _inverse_eigenpairs(solve, n, k, ids)


def _banded_shift_invert(N, k: int, ids: list[str]) -> tuple[np.ndarray, np.ndarray] | None:
    """Shift-invert with a banded Cholesky factor, or None when the piece is not a narrow band.

    The piece is put in reverse Cuthill-McKee order, which pulls a ring or a mesh into a band.
    A banded factor never fills outside the band, so its memory is known before it is built.
    """
    from scipy.linalg import cho_solve_banded, cholesky_banded
    from scipy.sparse.csgraph import reverse_cuthill_mckee

    n = N.shape[0]
    order = reverse_cuthill_mckee(N, symmetric_mode=True)
    entries = N[order][:, order].tocoo()
    band = int(np.abs(entries.row - entries.col).max())
    if band * BAND_SHARE > n or (band + 1) * n > BAND_STORAGE_LIMIT:
        return None
    lower = entries.row > entries.col
    shifted = np.zeros((band + 1, n))
    shifted[0] = 1.0 - _SHIFT
    shifted[entries.row[lower] - entries.col[lower], entries.col[lower]] = -entries.data[lower]
    factor = (cholesky_banded(shifted, lower=True), True)
    w, v = _inverse_eigenpairs(lambda x: cho_solve_banded(factor, x), n, k,
                               [ids[i] for i in order])
    unordered = np.empty_like(v)
    unordered[order] = v
    return w, unordered


def _approximate(ids: list[str], N, k: int,
                 trivial: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """The last resort: a fixed number of block iterations (LOBPCG), whatever they reach.

    trivial is the known eigenvector for eigenvalue zero, as a column. Returns it and k
    approximate eigenpairs, and the largest residual among them.
    """
    import scipy.sparse.linalg as spl

    block = np.column_stack([_start_vector(ids, salt) for salt in range(k)])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # it reports not converging; the residual is returned
        w, v = spl.lobpcg(N, block, Y=trivial, tol=1e-8, maxiter=APPROXIMATE_ITERATIONS,
                          largest=True)
    residual = float(np.linalg.norm(N @ v - v * w, axis=0).max())
    return np.r_[0.0, 1.0 - w], np.column_stack([trivial, v]), residual


def _sparse_eigenpairs(ids: list[str], N, k: int, trivial: np.ndarray,
                       notes: list[str] | None = None) -> tuple[np.ndarray, np.ndarray]:
    """The k + 1 smallest eigenpairs of the normalized Laplacian of one large connected piece.

    Lanczos on the largest eigenvalues of N is quick on a well-knit piece and factorizes
    nothing; factorizing one is what used to take a minute at 10,000 nodes. Two shapes crowd
    the small eigenvalues together and make Lanczos crawl, and both are cheap to solve exactly
    by shift-invert: a piece with hanging trees and chains (they are eliminated, see
    _peeled_shift_invert), and a narrow band (a ring lattice, a mesh). Every solver has a fixed
    allowance. If the one chosen runs out, the piece gets approximate vectors from a fixed
    number of block iterations and a note says so, so no shape runs for minutes.
    """
    n = N.shape[0]
    try:
        peeled = _peel(N)
        if peeled.sum() * PEEL_SHARE >= n:
            return _peeled_shift_invert(N, k + 1, ids, peeled)
        banded = _banded_shift_invert(N, k + 1, ids)
        if banded is not None:
            return banded
        return _lanczos(N, k + 1, ids, LANCZOS_RESTARTS)
    except _NotConvergedError:
        w, v, residual = _approximate(ids, N, k, trivial)
    if notes is not None:
        notes.append(
            f"The eigen-solver did not converge on a connected piece of {n} nodes, so that "
            f"piece's positions are approximate (largest eigenvector residual {residual:.0e}). "
            "Read its fine detail with care, and compare with a force-directed layout.")
    return w, v


def _spectral_embedding(ids: list[str], A, dims: int,
                        notes: list[str] | None = None) -> np.ndarray:
    """Eigenvectors of one connected piece's normalized Laplacian: the smallest, minus the trivial one."""
    import scipy.sparse as sp

    n = A.shape[0]
    root = np.sqrt(np.asarray(A.sum(axis=1)).ravel())
    dinv = sp.diags(1.0 / root)
    N = (dinv @ A @ dinv).tocsr()
    if n <= DENSE_LIMIT:
        w, v = np.linalg.eigh(np.eye(n) - N.toarray())
    else:
        w, v = _sparse_eigenpairs(ids, N, dims, (root / np.linalg.norm(root))[:, None], notes)
    v = v[:, np.argsort(w, kind="stable")][:, 1 : dims + 1]
    # an eigenvector's sign is arbitrary; fix it so the same piece is never mirrored
    return v * np.where((v**3).sum(axis=0) < 0, -1.0, 1.0)


def _pieces(A) -> list[np.ndarray]:
    """Connected pieces as sorted index arrays, largest first, ties broken by smallest node id.

    Indices follow the sorted node ids, so a piece's smallest id is its first index.
    """
    from scipy.sparse.csgraph import connected_components

    count, label = connected_components(A, directed=False)
    sizes = np.bincount(label, minlength=count)
    pieces = np.split(np.argsort(label, kind="stable"), np.cumsum(sizes)[:-1])
    return sorted(pieces, key=lambda p: (-len(p), int(p[0])))


def _small_piece_block(cells: list[tuple[np.ndarray, np.ndarray]]) -> list[tuple[np.ndarray, np.ndarray]]:
    """Pieces under 5 nodes gathered into one square grid, so many isolates form a block, not a row."""
    if not cells:
        return []
    size = max(float(np.ptp(c, axis=0).max()) for _, c in cells) + 1.0
    columns = int(np.ceil(np.sqrt(len(cells))))
    placed = [local + np.array([(j % columns) * size, -(j // columns) * size])
              for j, (_, local) in enumerate(cells)]
    return [(np.concatenate([p for p, _ in cells]), np.vstack(placed))]


def _spectral_layout(ids: list[str], A, dims: int, projection: str,
                     notes: list[str] | None = None) -> tuple[np.ndarray, str]:
    """Spectral positions, one piece at a time, packed in rows.

    Each extra piece adds a zero eigenvalue, and a solver returns those in an arbitrary mix,
    so embedding a graph in pieces whole gives a layout that depends on node order. Pieces
    under 5 nodes sit on a small circle in id order, gathered into one block; each piece's area
    follows its node count.
    """
    xy = np.zeros((len(ids), 2))
    method = "spectral"
    cells = []
    for j, p in enumerate(_pieces(A)):
        if len(p) >= 5:
            emb = _spectral_embedding([ids[i] for i in p], A[p][:, p],
                                      max(2, min(dims, len(p) - 2)), notes)
            local, used = _project(emb, projection, "spectral")
            if j == 0:
                method = used
        else:
            angle = 2 * np.pi * np.arange(len(p)) / len(p)  # p is in id order
            local = np.column_stack([np.cos(angle), np.sin(angle)]) if len(p) > 1 else np.zeros((1, 2))
        local = local - local.mean(axis=0)
        spread = float(local.std(axis=0).max())
        cells.append((p, local * (np.sqrt(len(p)) / spread) if spread > 0 else local))
    cells = [c for c in cells if len(c[0]) >= 5] + _small_piece_block([c for c in cells if len(c[0]) < 5])
    # shelf packing: left to right, a new row when the next piece would overflow
    gap = 2.0
    boxes = [(c.min(axis=0), c.max(axis=0)) for _, c in cells]
    area = sum(float(np.prod(hi - lo + gap)) for lo, hi in boxes)
    row_width = max(max(float(hi[0] - lo[0]) for lo, hi in boxes), 1.3 * np.sqrt(area))
    x = y = row_height = 0.0
    for (p, local), (lo, hi) in zip(cells, boxes):
        w, h = float(hi[0] - lo[0]), float(hi[1] - lo[1])
        if x > 0 and x + w > row_width:
            x, y, row_height = 0.0, y - row_height - gap, 0.0
        xy[p] = local + np.array([x - lo[0], y - hi[1]])
        x += w + gap
        row_height = max(row_height, h)
    return xy, method


# Two-step connections worked out at once for the role features (about 12 bytes each). A hub of
# 50,000 ties has 2.5 billion, so they are taken a block of nodes at a time.
TWO_STEP_BUDGET = 2_000_000


def _triangles_and_reach(B, deg: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per node: the triangles it is in, and how many nodes are within two steps of it."""
    tri, reach = np.zeros(len(deg)), np.zeros(len(deg))
    # A node's two-step connections are its neighbours' ties, so this bounds each block's size.
    blocks = np.cumsum(B @ deg) // TWO_STEP_BUDGET
    starts = np.flatnonzero(np.diff(blocks, prepend=-1.0))
    for a, b in zip(starts, [*starts[1:], len(deg)]):
        rows = B[a:b]
        two = rows @ B
        tri[a:b] = np.asarray(two.multiply(rows).sum(axis=1)).ravel() / 2.0
        reach[a:b] = np.diff((two + rows).tocsr().indptr)
    return tri, reach - (deg > 0)  # two steps lead back to the node itself


def _role_feature_table(A) -> np.ndarray:
    """Twelve raw role features per node, on the unweighted graph (edge weights are ignored).

    Six local ones (log degree, mean and max neighbour log degree, clustering, log triangles,
    log two-hop neighbourhood size) and the neighbour mean of each (one ReFeX-style recursion).
    Nodes in the same position in distant parts of the graph get the same features, which is
    what lets a hub sit next to another hub it shares no neighbours with.
    """
    import scipy.sparse as sp

    B = (A > 0).astype(float).tocsr()
    deg = np.asarray(B.sum(axis=1)).ravel()
    safe = np.maximum(deg, 1.0)
    logdeg = np.log1p(deg)
    nbr_mean = (B @ logdeg) / safe
    nbr_max = np.zeros(len(deg))
    linked = np.flatnonzero(deg > 0)
    nbr_max[linked] = np.maximum.reduceat(logdeg[B.indices], B.indptr[linked])
    tri, two_hop = _triangles_and_reach(B, deg)
    pairs = deg * (deg - 1) / 2.0
    clustering = np.divide(tri, pairs, out=np.zeros_like(tri), where=pairs > 0)
    local = np.column_stack([logdeg, nbr_mean, nbr_max, clustering, np.log1p(tri), np.log1p(two_hop)])
    recursive = sp.diags(1.0 / safe) @ (B @ local)
    return np.hstack([local, recursive])


def _role_features(A) -> np.ndarray:
    """The role feature table, each column z-scored (constant columns become zero)."""
    F = _role_feature_table(A)
    sd = F.std(axis=0)
    return np.divide(F - F.mean(axis=0), sd, out=np.zeros_like(F), where=sd > 0)


def _pca2(emb: np.ndarray) -> np.ndarray:
    centred = emb - emb.mean(axis=0)
    _, _, vt = np.linalg.svd(centred, full_matrices=False)
    return np.asarray(centred @ vt[:2].T, dtype=float)


def _project(emb: np.ndarray, projection: str, base: str = "spectral") -> tuple[np.ndarray, str]:
    """2D projection ladder: umap -> tsne -> base.

    base "spectral": the first two embedding dims (the classic spectral layout).
    base "pca": the first two principal components (for feature embeddings).
    """
    n = emb.shape[0]
    if projection in ("auto", "umap"):
        try:
            import umap  # type: ignore

            xy = umap.UMAP(
                n_neighbors=min(15, max(2, n - 1)), min_dist=0.3, random_state=7
            ).fit_transform(emb)
            return np.asarray(xy, dtype=float), "umap"
        except ImportError:
            if projection == "umap":
                raise
    if projection in ("auto", "tsne"):
        try:
            from sklearn.manifold import TSNE  # type: ignore

            xy = TSNE(
                n_components=2, perplexity=min(30.0, max(2.0, (n - 1) / 3.0)), random_state=7
            ).fit_transform(emb)
            return np.asarray(xy, dtype=float), "tsne"
        except ImportError:
            if projection == "tsne":
                raise
    if base == "pca":
        return _pca2(emb), "pca"
    # base path: the two lowest-frequency non-trivial eigenvectors ARE the
    # classic spectral layout (they preserve coarse geometry; PCA over the
    # equal-variance eigenvector set would scramble frequencies instead)
    xy = emb[:, :2].copy()
    return xy - xy.mean(axis=0), "spectral"


BASES = ("role", "spectral")


def compute_similarity_positions(
    graph: dict, dims: int = 8, projection: str = "auto", extent: float = 900.0,
    basis: str = "spectral", notes: list[str] | None = None,
) -> tuple[list[dict], str]:
    """Positions for every node, by structural similarity.

    graph: the dict produced by parse_gexf. basis: "role" (role features) or "spectral"
    (Laplacian eigenmaps). projection: "auto", "umap", "tsne", or the base projection,
    named "spectral" or "pca" (either name gives the basis's own base). Returns
    ([{id, x, y}, ...], method), where method names the projection actually used. notes, when
    given, receives a sentence for each piece whose embedding is approximate.
    """
    if basis not in BASES:
        raise ValueError(f"basis must be one of {', '.join(BASES)}, not {basis!r}")
    ids, A = _adjacency(graph, weighted=basis == "spectral")
    n = len(ids)
    if n < 5:
        raise ValueError("similarity layout needs at least 5 nodes")
    if A.nnz == 0:
        raise ValueError("similarity layout needs edges (the graph has none"
                         + (" that weigh more than 0)" if graph["edges"] else ")"))
    if basis == "role":
        xy, method = _project(_role_features(A), projection, "pca")
    else:
        xy, method = _spectral_layout(ids, A, dims, projection, notes)
    xy = xy - xy.mean(axis=0)
    spread = float(max(xy.std(axis=0).max(), 1e-9))
    xy = xy * (extent / (spread * 4.0))
    place = dict(zip(ids, xy.tolist()))
    return [{"id": k, "x": place[k][0], "y": place[k][1]}
            for k in (node["key"] for node in graph["nodes"])], method
