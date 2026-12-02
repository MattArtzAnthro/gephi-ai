"""The similarity layout is reproducible, order-independent, accurate and quick.

Reproducible: the same graph gives the same bytes in every run and every Python process.
Order-independent: the order nodes and edges arrive in changes nothing.
Accurate: the embedding is the Laplacian eigenmap, checked against a dense reference.
Quick: 10,000 nodes and 50,000 edges in seconds.
"""

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest

from gephi_mcp_viewer import similarity
from gephi_mcp_viewer.similarity import _adjacency, compute_similarity_positions

SERVER = Path(__file__).resolve().parent.parent


# ─── Graphs ─────────────────────────────────────────────────────

def _graph(names, pairs, weights=None):
    edges = [{"source": s, "target": t} for s, t in pairs]
    if weights is not None:
        edges = [dict(e, weight=float(w)) for e, w in zip(edges, weights)]
    return {"nodes": [{"key": k} for k in names], "edges": edges}


def irregular(n, seed=3, weighted=False):
    """A path with random chords: one piece, and no symmetry, so eigenvalues are distinct."""
    rng = np.random.default_rng(seed)
    names = [f"v{i}" for i in range(n)]
    pairs = [(names[i], names[i + 1]) for i in range(n - 1)]
    pairs += [(names[a], names[b]) for a, b in rng.integers(0, n, (n, 2)) if a != b]
    return _graph(names, pairs, rng.integers(1, 6, len(pairs)) if weighted else None)


def cycle(n):
    names = [f"c{i}" for i in range(n)]
    return _graph(names, [(names[i], names[(i + 1) % n]) for i in range(n)])


def star(leaves):
    names = ["hub"] + [f"leaf{i}" for i in range(leaves)]
    return _graph(names, [("hub", leaf) for leaf in names[1:]])


def complete_bipartite(a, b):
    left, right = [f"l{i}" for i in range(a)], [f"r{i}" for i in range(b)]
    return _graph(left + right, [(x, y) for x in left for y in right])


def copies(graph, count):
    """Disjoint copies of one graph, each with its own prefix on the node ids."""
    nodes, edges = [], []
    for c in range(count):
        nodes += [{"key": f"k{c}_{n['key']}"} for n in graph["nodes"]]
        edges += [dict(e, source=f"k{c}_{e['source']}", target=f"k{c}_{e['target']}")
                  for e in graph["edges"]]
    return {"nodes": nodes, "edges": edges}


def reordered(graph, seed=11):
    """The same graph with nodes and edges shuffled and every other edge written backwards."""
    rng = np.random.default_rng(seed)
    nodes = [graph["nodes"][i] for i in rng.permutation(len(graph["nodes"]))]
    edges = [graph["edges"][i] for i in rng.permutation(len(graph["edges"]))]
    edges = [dict(e, source=e["target"], target=e["source"]) if i % 2 else e
             for i, e in enumerate(edges)]
    return {"nodes": nodes, "edges": edges}


def by_id(positions):
    return {p["id"]: (p["x"], p["y"]) for p in positions}


GRAPHS = {
    "distinct eigenvalues, dense solver": lambda: irregular(120),
    "distinct eigenvalues, weighted": lambda: irregular(120, weighted=True),
    "distinct eigenvalues, sparse solver": lambda: irregular(1700),
    "cycle": lambda: cycle(40),
    "star": lambda: star(30),
    "complete bipartite": lambda: complete_bipartite(6, 9),
    "disjoint copies": lambda: copies(irregular(30), 3),
    "long cycle, sparse solver": lambda: cycle(1600),
    "tree, shift-invert solver": lambda: tree(1700),
    "mesh, banded solver": lambda: grid(45),
}


# ─── Reproducible ───────────────────────────────────────────────

_IN_A_FRESH_PROCESS = """
import hashlib, json, sys
sys.path.insert(0, sys.argv[1])
from tests.test_similarity_layout import GRAPHS
from gephi_mcp_viewer.similarity import compute_similarity_positions
out = {}
for name, make in GRAPHS.items():
    for basis, projection in (("spectral", "spectral"), ("role", "pca")):
        positions, _ = compute_similarity_positions(make(), basis=basis, projection=projection)
        out[f"{name} / {basis}"] = hashlib.sha256(json.dumps(positions).encode()).hexdigest()
print(json.dumps(out))
"""


def _fresh_process(hash_seed):
    env = dict(os.environ, PYTHONHASHSEED=str(hash_seed))
    done = subprocess.run([sys.executable, "-c", _IN_A_FRESH_PROCESS, str(SERVER)],  # noqa: S603
                          capture_output=True, text=True, env=env, cwd=SERVER, timeout=300)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_two_python_processes_give_byte_identical_positions():
    # The sparse eigensolver used to start from a random vector, so a graph over 1,500 nodes
    # got a different layout on every run. PYTHONHASHSEED differs so nothing may lean on hash().
    first, second = _fresh_process(1), _fresh_process(2)

    differing = [name for name in first if first[name] != second[name]]
    assert not differing, f"layouts differ between two processes: {differing}"
    assert len(first) == 2 * len(GRAPHS)


def test_two_runs_in_one_process_give_identical_positions():
    graph = irregular(1700)

    a, _ = compute_similarity_positions(graph, projection="spectral")
    b, _ = compute_similarity_positions(graph, projection="spectral")

    assert a == b


# ─── Order-independent ──────────────────────────────────────────

@pytest.mark.parametrize("name", list(GRAPHS))
@pytest.mark.parametrize("basis,projection", [("spectral", "spectral"), ("role", "pca")])
def test_the_order_of_nodes_and_edges_changes_no_position(name, basis, projection):
    # Gephi exports nodes and edges in whatever order it holds them. Every node must land on
    # exactly the same point however the same graph is written down, repeated eigenvalues or not.
    graph = GRAPHS[name]()

    a, _ = compute_similarity_positions(graph, basis=basis, projection=projection)
    b, _ = compute_similarity_positions(reordered(graph), basis=basis, projection=projection)

    assert by_id(a) == by_id(b)


def test_positions_come_back_in_the_order_the_nodes_were_given():
    graph = reordered(irregular(40))

    positions, _ = compute_similarity_positions(graph, projection="spectral")

    assert [p["id"] for p in positions] == [n["key"] for n in graph["nodes"]]


def test_renaming_the_nodes_keeps_the_shape_when_eigenvalues_are_distinct():
    # New ids change the order the work is done in and the solver's start vector. With distinct
    # eigenvalues the eigenvectors are still fixed up to sign, so distances must not move.
    graph = irregular(1700)
    names = {n["key"]: f"renamed-{(7 * i) % 1700:04d}" for i, n in enumerate(graph["nodes"])}
    renamed = {"nodes": [{"key": names[n["key"]]} for n in graph["nodes"]],
               "edges": [{"source": names[e["source"]], "target": names[e["target"]]}
                         for e in graph["edges"]]}

    a = by_id(compute_similarity_positions(graph, projection="spectral")[0])
    b = by_id(compute_similarity_positions(renamed, projection="spectral")[0])

    sample = [n["key"] for n in graph["nodes"][::17]]
    pa = np.array([a[k] for k in sample])
    pb = np.array([b[names[k]] for k in sample])
    da = np.linalg.norm(pa[:, None] - pa[None], axis=2)
    db = np.linalg.norm(pb[:, None] - pb[None], axis=2)
    assert np.abs(da - db).max() < 1e-3, "on a 900-unit map, distances moved"


def test_the_solver_start_vector_follows_node_ids_not_their_order():
    ids = [f"n{i}" for i in range(50)]

    forward = similarity._start_vector(ids)
    backward = similarity._start_vector(ids[::-1])

    assert np.array_equal(forward, backward[::-1])
    assert len(set(forward.tolist())) == 50, "every node needs its own start value"
    expected = int.from_bytes(hashlib.blake2b(b"n0", digest_size=8).digest(), "little")
    assert forward[0] == expected / 2.0**64 - 0.5


# ─── Accurate: the embedding is the Laplacian eigenmap ──────────

def _reference(graph):
    """Smallest eigenvalues of the normalized Laplacian by dense eigh, and the Laplacian."""
    adjacency = _adjacency(graph)[1].toarray()
    d = 1.0 / np.sqrt(adjacency.sum(axis=1))
    laplacian = np.eye(len(adjacency)) - d[:, None] * adjacency * d[None, :]
    return np.linalg.eigvalsh(laplacian), laplacian


def tree(n, seed=5):
    """A random tree: every node after the first hangs off an earlier one."""
    rng = np.random.default_rng(seed)
    names = [f"t{i}" for i in range(n)]
    return _graph(names, [(names[i], names[int(rng.integers(0, i))]) for i in range(1, n)])


def path(n):
    names = [f"q{i:05d}" for i in range(n)]
    return _graph(names, list(zip(names, names[1:])))


ONE_PIECE = {
    "irregular 300": lambda: irregular(300),
    "irregular 1500, weighted": lambda: irregular(1500, weighted=True),
    "cycle 60": lambda: cycle(60),
    "cycle 1500": lambda: cycle(1500),
    "star 200": lambda: star(200),
    "complete bipartite 30x50": lambda: complete_bipartite(30, 50),
    "tree 1500": lambda: tree(1500),
    "path 400": lambda: path(400),
}


def _force(monkeypatch, solver):
    """Send every piece to one solver, whatever its size and shape."""
    monkeypatch.setattr(similarity, "DENSE_LIMIT", 10**9 if solver == "dense" else 0)
    monkeypatch.setattr(similarity, "_core_size", lambda _: 0 if solver == "shift-invert" else 10**9)
    monkeypatch.setattr(similarity, "BAND_SHARE", 0 if solver == "band" else 10**9)


@pytest.mark.parametrize("name", list(ONE_PIECE))
@pytest.mark.parametrize("solver", ["dense", "lanczos", "shift-invert", "band"])
def test_the_embedding_is_made_of_laplacian_eigenvectors(name, solver, monkeypatch):
    # All four solvers are held to the dense reference, repeated eigenvalues included: each
    # column must be an eigenvector (small residual) and the eigenvalues must be the smallest
    # non-trivial ones, with their multiplicity. Lanczos from a single start vector finds one
    # eigenvector per distinct eigenvalue, so on the 1,500-node ring it used to return every
    # other eigenvalue until the repeated ones were looked for.
    _force(monkeypatch, solver)
    graph = ONE_PIECE[name]()
    ids, adjacency = _adjacency(graph)
    reference, laplacian = _reference(graph)
    dims = 8

    v = similarity._spectral_embedding(ids, adjacency, dims)

    assert v.shape == (len(ids), dims)
    np.testing.assert_allclose(v.T @ v, np.eye(dims), atol=1e-6, err_msg="not orthonormal")
    values = np.einsum("ij,ij->j", v, laplacian @ v)
    residual = np.linalg.norm(laplacian @ v - v * values, axis=0)
    assert residual.max() < 1e-6, f"not eigenvectors: residuals {residual}"
    np.testing.assert_allclose(np.sort(values), reference[1:dims + 1], atol=1e-7)


@pytest.mark.parametrize("solver", ["lanczos", "shift-invert", "band"])
@pytest.mark.parametrize("name", ["irregular 300", "cycle 60", "star 200", "tree 1500"])
def test_the_iterative_solvers_repeat_themselves_within_one_process(name, solver, monkeypatch):
    # Graphs with few distinct eigenvalues exhaust the start vector, and the solver then draws
    # its own; that draw is seeded too.
    _force(monkeypatch, solver)
    ids, adjacency = _adjacency(ONE_PIECE[name]())

    first = similarity._spectral_embedding(ids, adjacency, 8)
    second = similarity._spectral_embedding(ids, adjacency, 8)

    assert np.array_equal(first, second)


def test_disjoint_copies_of_one_graph_get_the_same_shape_each():
    # Every copy has the same eigenvalues, so the copies are laid out one at a time; each must
    # come out as the same drawing, up to a mirror image.
    one = irregular(60)
    graph = copies(one, 3)

    xy = by_id(compute_similarity_positions(graph, projection="spectral")[0])

    def shape(c):
        pts = np.array([xy[f"k{c}_{n['key']}"] for n in one["nodes"]])
        return np.linalg.norm(pts[:, None] - pts[None], axis=2)

    np.testing.assert_allclose(shape(1), shape(0), atol=1e-6)
    np.testing.assert_allclose(shape(2), shape(0), atol=1e-6)


# ─── Which solver a piece gets ──────────────────────────────────

def _solvers_used(monkeypatch, graph):
    used = []
    for name in ("_lanczos", "_shift_invert", "_inverse_eigenpairs"):
        real = getattr(similarity, name)
        monkeypatch.setattr(similarity, name,
                            lambda *a, _real=real, _name=name: used.append(_name) or _real(*a))
    compute_similarity_positions(graph, projection="spectral")
    return ["banded" if name == "_inverse_eigenpairs" else name for name in used
            if not (name == "_inverse_eigenpairs" and "_shift_invert" in used)]


def test_a_piece_at_the_dense_limit_is_solved_densely(monkeypatch):
    assert _solvers_used(monkeypatch, irregular(similarity.DENSE_LIMIT)) == []


def test_a_well_knit_piece_above_the_dense_limit_goes_to_lanczos(monkeypatch):
    assert _solvers_used(monkeypatch, irregular(similarity.DENSE_LIMIT + 1)) == ["_lanczos"]


def test_a_tree_above_the_dense_limit_goes_to_shift_invert(monkeypatch):
    # Lanczos needs about a minute on a 50,000-node tree; factorizing a tree costs nothing.
    assert _solvers_used(monkeypatch, tree(similarity.DENSE_LIMIT + 1)) == ["_shift_invert"]


def grid(side):
    names = [[f"g{i:03d}_{j:03d}" for j in range(side)] for i in range(side)]
    pairs = [(names[i][j], names[i + 1][j]) for i in range(side - 1) for j in range(side)]
    pairs += [(names[i][j], names[i][j + 1]) for i in range(side) for j in range(side - 1)]
    return _graph([k for row in names for k in row], pairs)


@pytest.mark.parametrize("make", [lambda: cycle(1600), lambda: grid(45)], ids=["ring", "mesh"])
def test_a_ring_or_mesh_above_the_dense_limit_goes_to_the_banded_factor(monkeypatch, make):
    # Lanczos crawls on these (a 50,000-node ring never finishes); in the right order they are
    # a narrow band, which factorizes in a known, small amount of memory.
    assert _solvers_used(monkeypatch, make()) == ["banded"]


def test_a_band_too_big_to_store_is_left_to_lanczos(monkeypatch):
    monkeypatch.setattr(similarity, "BAND_STORAGE_LIMIT", 1600 * 2)

    assert _solvers_used(monkeypatch, cycle(1600)) == ["_lanczos"]


def test_the_banded_factor_gives_the_same_layout_as_lanczos(monkeypatch):
    # An irregular mesh has distinct eigenvalues, so both solvers must draw the same picture.
    graph = grid(45)
    extra = np.random.default_rng(2).integers(0, 44, (40, 2))
    graph["edges"] += [{"source": f"g{i:03d}_{j:03d}", "target": f"g{i + 1:03d}_{j + 1:03d}"}
                       for i, j in extra]
    banded = by_id(compute_similarity_positions(graph, projection="spectral")[0])
    monkeypatch.setattr(similarity, "BAND_SHARE", 10**9)

    lanczos = by_id(compute_similarity_positions(graph, projection="spectral")[0])

    worst = max(abs(a - b) for k in banded for a, b in zip(banded[k], lanczos[k]))
    assert worst < 1e-3, "on a 900-unit map the two solvers disagree"


def test_a_mostly_hanging_piece_goes_to_shift_invert_only_while_its_core_is_small(monkeypatch):
    # A 400-node core with four leaves on every core node: 2,000 nodes, four fifths of them
    # hanging. The core is what would be factorized, so its size decides.
    core = irregular(400)
    names = [n["key"] for n in core["nodes"]]
    leaves = [(k, f"{k}-leaf{j}") for k in names for j in range(4)]
    graph = _graph(names + [leaf for _, leaf in leaves],
                   [(e["source"], e["target"]) for e in core["edges"]] + leaves)

    assert _solvers_used(monkeypatch, graph) == ["_shift_invert"]

    monkeypatch.setattr(similarity, "DIRECT_CORE_LIMIT", 399)
    assert _solvers_used(monkeypatch, graph) == ["_lanczos"]


def test_core_size_counts_what_is_left_after_stripping_leaves():
    def core(graph):
        return similarity._core_size(_adjacency(graph)[1])

    lollipop = cycle(6)
    lollipop["nodes"] += [{"key": "s1"}, {"key": "s2"}]
    lollipop["edges"] += [{"source": "c0", "target": "s1"}, {"source": "s1", "target": "s2"}]

    assert core(cycle(6)) == 6
    assert core(lollipop) == 6, "the two-node tail is stripped, the ring stays"
    assert core(star(5)) == 1
    assert core(path(9)) == 1
    assert core(tree(50)) == 1


def test_a_piece_that_does_not_converge_is_refused_with_advice(monkeypatch):
    # A long ring's smallest eigenvalues are crowded together; with one restart Lanczos cannot
    # finish. The tool turns a ValueError into an error the person can act on.
    monkeypatch.setattr(similarity, "LANCZOS_RESTARTS", 1)
    monkeypatch.setattr(similarity, "BAND_SHARE", 10**9)

    with pytest.raises(ValueError, match="did not converge.*basis='role'"):
        compute_similarity_positions(cycle(1600), projection="spectral")


def test_the_solver_restarts_are_seeded_only_where_scipy_accepts_a_seed(monkeypatch):
    import scipy.sparse.linalg as spl

    seen = {}

    def old_eigsh(matrix, k=6, v0=None):  # scipy before 1.17 has no rng argument
        seen.update(k=k, v0=v0)
        return "old"

    def new_eigsh(matrix, k=6, v0=None, rng=None):
        seen.update(rng=rng)
        return "new"

    monkeypatch.setattr(spl, "eigsh", old_eigsh)
    assert similarity._eigsh(None, k=3, v0=1) == "old"
    assert seen == {"k": 3, "v0": 1}

    monkeypatch.setattr(spl, "eigsh", new_eigsh)
    assert similarity._eigsh(None, k=3) == "new"
    assert seen["rng"].random() == np.random.default_rng(0).random()


def test_a_node_listed_twice_is_placed_once_and_reported_for_each_row():
    graph = irregular(30)
    graph["nodes"].append(dict(graph["nodes"][0]))

    positions, _ = compute_similarity_positions(graph, projection="spectral")

    assert len(positions) == 31
    assert positions[0] == positions[-1]


# ─── Quick ──────────────────────────────────────────────────────

def random_graph(n, m, seed=1):
    rng = np.random.default_rng(seed)
    names = [f"n{i}" for i in range(n)]
    return _graph(names, [(names[a], names[b]) for a, b in rng.integers(0, n, (m, 2)) if a != b])


def test_10000_nodes_and_50000_edges_are_laid_out_within_the_time_bound():
    # About 64 seconds before the solver was replaced (a median of 179 on a busy machine) and
    # about 0.5 after on that busy machine, 1.4 at worst. The bound is three times the worst.
    graph = random_graph(10_000, 50_000)

    started = time.perf_counter()
    positions, method = compute_similarity_positions(graph, projection="spectral")
    elapsed = time.perf_counter() - started

    assert len(positions) == 10_000 and method == "spectral"
    assert elapsed < TIME_BOUND_SECONDS, f"took {elapsed:.1f} s"


TIME_BOUND_SECONDS = 5.0
