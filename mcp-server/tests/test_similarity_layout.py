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
import tracemalloc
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
    "tree, peeled": lambda: tree(1700),
    "core with chains, peeled": lambda: core_with_chains(1700, 8000),
    "mixture, peeled": lambda: mixture(1700, 8000),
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


def grid(side):
    names = [[f"g{i:03d}_{j:03d}" for j in range(side)] for i in range(side)]
    pairs = [(names[i][j], names[i + 1][j]) for i in range(side - 1) for j in range(side)]
    pairs += [(names[i][j], names[i][j + 1]) for i in range(side) for j in range(side - 1)]
    return _graph([k for row in names for k in row], pairs)


# The shapes whose smallest eigenvalues crowd together near zero. n nodes, about m edges.

def _numbered(n, pairs):
    return _graph([f"n{i}" for i in range(n)], [(f"n{a}", f"n{b}") for a, b in pairs])


def _knit(size, m, rng, offset=0):
    """A well-knit part: a ring through its nodes plus m random ties."""
    ring = [(offset + i, offset + (i + 1) % size) for i in range(size)]
    return ring + [(offset + int(a), offset + int(b)) for a, b in rng.integers(0, size, (m, 2))
                   if a != b]


def _clique(nodes):
    return [(a, b) for i, a in enumerate(nodes) for b in nodes[i + 1:]]


def _hang(pairs, anchors, first, last, lengths, rng, tie_far_end=False):
    """Chains over nodes first..last-1, each off a random anchor, optionally tied back at the far end."""
    v = first
    while v < last:
        prev = int(rng.integers(0, anchors))
        for _ in range(min(int(rng.integers(*lengths)), last - v)):
            pairs.append((prev, v))
            prev = v
            v += 1
        if tie_far_end:
            pairs.append((prev, int(rng.integers(0, anchors))))


def core_with_chains(n, m, seed=1):
    """Half the nodes a well-knit core; the rest chains of 5 to 200 hanging off it."""
    rng = np.random.default_rng(seed)
    pairs = _knit(n // 2, m - n, rng)
    _hang(pairs, n // 2, n // 2, n, (5, 200), rng)
    return _numbered(n, pairs)


def core_with_long_paths(n, m, seed=1):
    """A well-knit core of a fifth of the nodes; the rest long paths tied to it at both ends."""
    rng = np.random.default_rng(seed)
    pairs = _knit(n // 5, m - n, rng)
    _hang(pairs, n // 5, n // 5, n, (n // 100, n // 16), rng, tie_far_end=True)
    return _numbered(n, pairs)


def barbell(n, m, seed=1):
    """Two cliques holding the edges, joined by a path through every other node."""
    k = max(4, int(np.sqrt(m)))
    between = [k - 1, *range(2 * k, n), k]
    return _numbered(n, _clique(range(k)) + _clique(range(k, 2 * k)) + list(zip(between, between[1:])))


def lollipop(n, m, seed=1):
    """One clique holding the edges, with a path through every other node hanging off it."""
    k = max(4, int(np.sqrt(2 * m)))
    tail = [0, *range(k, n)]
    return _numbered(n, _clique(range(k)) + list(zip(tail, tail[1:])))


def caterpillar(n, m=None, seed=1):
    """A spine of a fifth of the nodes, each spine node with four leaves."""
    spine = n // 5
    return _numbered(n, [(i, i + 1) for i in range(spine - 1)]
                     + [(v % spine, v) for v in range(spine, n)])


def mixture(n, m, seed=1):
    """A core with hanging chains, long paths tied at both ends, a clique at the end of a long
    path, and a caterpillar."""
    rng = np.random.default_rng(seed)
    core = n // 4
    pairs = _knit(core, max(core, m - n - n // 2), rng)
    _hang(pairs, core, core, n // 2, (5, 200), rng)
    _hang(pairs, core, n // 2, 3 * n // 4, (n // 100, n // 16), rng, tie_far_end=True)
    v = 3 * n // 4
    size = max(4, int(np.sqrt(n)))
    pairs += _clique(range(v, v + size))
    line = [v, *range(v + size, 7 * n // 8), 0]
    pairs += list(zip(line, line[1:]))
    v = 7 * n // 8
    spine = list(range(v, v + (n - v) // 5))
    pairs += list(zip(spine, spine[1:])) + [(spine[0], 1)]
    pairs += [(spine[u % len(spine)], u) for u in range(spine[-1] + 1, n)]
    return _numbered(n, pairs)


SLOW_SHAPES = {"core with chains": core_with_chains, "core with long paths": core_with_long_paths,
               "barbell": barbell, "lollipop": lollipop, "caterpillar": caterpillar,
               "mixture": mixture}

ONE_PIECE = {
    "irregular 300": lambda: irregular(300),
    "irregular 1500, weighted": lambda: irregular(1500, weighted=True),
    "cycle 60": lambda: cycle(60),
    "cycle 1500": lambda: cycle(1500),
    "star 200": lambda: star(200),
    "complete bipartite 30x50": lambda: complete_bipartite(30, 50),
    "tree 1500": lambda: tree(1500),
    "path 400": lambda: path(400),
    **{f"{name} 600": (lambda make=make: make(600, 3000)) for name, make in SLOW_SHAPES.items()},
}
# Nothing peels off a complete bipartite graph, so the peeling solvers have nothing to do there.
PEELABLE = [name for name in ONE_PIECE if name != "complete bipartite 30x50"]
SOLVERS = ([("dense", name) for name in ONE_PIECE] + [("lanczos", name) for name in ONE_PIECE]
           + [("band", name) for name in ONE_PIECE]
           + [("peeled, core factorized", name) for name in PEELABLE]
           + [("peeled, core by conjugate gradients", name) for name in PEELABLE])


def _force(monkeypatch, solver):
    """Send every piece to one solver, whatever its size and shape."""
    monkeypatch.setattr(similarity, "DENSE_LIMIT", 10**9 if solver == "dense" else 0)
    monkeypatch.setattr(similarity, "PEEL_SHARE", 10**9 if solver.startswith("peeled") else 0)
    monkeypatch.setattr(similarity, "DIRECT_CORE_LIMIT",
                        10**9 if solver == "peeled, core factorized" else 0)
    monkeypatch.setattr(similarity, "BAND_SHARE", 0 if solver == "band" else 10**9)
    # Small test graphs need more of these than a large one is given; running out is tested apart.
    monkeypatch.setattr(similarity, "LANCZOS_RESTARTS", 20_000)
    monkeypatch.setattr(similarity, "CG_ITERATIONS", 5_000)
    monkeypatch.setattr(similarity, "_approximate", None)


@pytest.mark.parametrize("solver,name", SOLVERS)
def test_the_embedding_is_made_of_laplacian_eigenvectors(name, solver, monkeypatch):
    # Every exact solver is held to the dense reference, repeated eigenvalues included: each
    # column must be an eigenvector (small residual) and the eigenvalues must be the smallest
    # non-trivial ones, with their multiplicity. Lanczos from a single start vector finds one
    # eigenvector per distinct eigenvalue, so on the 1,500-node ring it used to return every
    # other eigenvalue until the repeated ones were looked for. Peeling the hanging trees and
    # chains is exact elimination, so its vectors are held to the same reference.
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


@pytest.mark.parametrize("solver", ["lanczos", "band", "peeled, core factorized",
                                    "peeled, core by conjugate gradients"])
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


# ─── Peeling ────────────────────────────────────────────────────

def _peeled(graph):
    ids, adjacency = _adjacency(graph)
    return {k for k, gone in zip(ids, similarity._peel(adjacency)) if gone}


def test_peeling_takes_hanging_trees_and_chains_and_keeps_the_knit_core():
    # A complete graph on five nodes, with a two-node tail on k0 and a three-node chain from
    # k1 round to k2.
    core = [f"k{i}" for i in range(5)]
    pairs = [(a, b) for i, a in enumerate(core) for b in core[i + 1:]]
    pairs += [("k0", "tail1"), ("tail1", "tail2")]
    pairs += [("k1", "chain1"), ("chain1", "chain2"), ("chain2", "chain3"), ("chain3", "k2")]
    graph = _graph(core + ["tail1", "tail2", "chain1", "chain2", "chain3"], pairs)

    assert _peeled(graph) == {"tail1", "tail2", "chain1", "chain2", "chain3"}


def test_peeling_a_tree_or_a_ring_keeps_one_node_as_the_core():
    for graph in (tree(40), path(9), star(6), cycle(12)):
        assert len(_peeled(graph)) == len(graph["nodes"]) - 1

    ring_with_tail = cycle(6)
    ring_with_tail["nodes"] += [{"key": "s1"}, {"key": "s2"}]
    ring_with_tail["edges"] += [{"source": "c3", "target": "s1"}, {"source": "s1", "target": "s2"}]
    assert _peeled(ring_with_tail) == {"s1", "s2", "c1", "c2", "c3", "c4", "c5"}, \
        "once the tail is gone a bare ring is left, and its first node is kept"


def test_nothing_peels_off_a_graph_without_hanging_parts():
    assert _peeled(complete_bipartite(4, 5)) == set()
    assert _peeled(grid(6)) == {"g000_000", "g000_005", "g005_000", "g005_005"}, "the corners"


# ─── Which solver a piece gets ──────────────────────────────────

def _solvers_used(monkeypatch, graph, **kwargs):
    used = []
    for name in ("_lanczos", "_peeled_shift_invert", "_banded_shift_invert", "_approximate"):
        real = getattr(similarity, name)

        def spy(*a, _real=real, _name=name):
            out = _real(*a)
            if out is not None:
                used.append(_name)
            return out

        monkeypatch.setattr(similarity, name, spy)
    compute_similarity_positions(graph, projection="spectral", **kwargs)
    return used


def test_a_piece_at_the_dense_limit_is_solved_densely(monkeypatch):
    assert _solvers_used(monkeypatch, irregular(similarity.DENSE_LIMIT)) == []


def test_a_well_knit_piece_above_the_dense_limit_goes_to_lanczos(monkeypatch):
    rng = np.random.default_rng(8)
    graph = _numbered(1600, _knit(1600, 8000, rng))

    assert _solvers_used(monkeypatch, graph) == ["_lanczos"]


@pytest.mark.parametrize("name", [*SLOW_SHAPES, "tree", "ring"])
def test_a_piece_with_hanging_trees_and_chains_is_peeled(monkeypatch, name):
    # Lanczos needs about a minute on a 50,000-node tree and never finishes a 50,000-node
    # core with chains; eliminating the hanging parts costs nothing.
    make = {**SLOW_SHAPES, "tree": lambda n, m: tree(n), "ring": lambda n, m: cycle(n)}[name]

    assert _solvers_used(monkeypatch, make(1600, 8000)) == ["_peeled_shift_invert"]


def test_a_mesh_above_the_dense_limit_goes_to_the_banded_factor(monkeypatch):
    # Lanczos crawls on a mesh; in the right order it is a narrow band, which factorizes in a
    # known, small amount of memory. Only its four corners peel, far too few to matter.
    assert _solvers_used(monkeypatch, grid(45)) == ["_banded_shift_invert"]


def test_a_band_too_big_to_store_is_left_to_lanczos(monkeypatch):
    monkeypatch.setattr(similarity, "BAND_STORAGE_LIMIT", 45 * 45)
    monkeypatch.setattr(similarity, "LANCZOS_RESTARTS", 20_000)

    assert _solvers_used(monkeypatch, grid(45)) == ["_lanczos"]


def test_the_exact_solvers_draw_the_same_picture(monkeypatch):
    # An irregular mesh has distinct eigenvalues, so the banded factor and Lanczos must agree;
    # so must peeling and Lanczos on a core with chains.
    mesh = grid(45)
    extra = np.random.default_rng(2).integers(0, 44, (40, 2))
    mesh["edges"] += [{"source": f"g{i:03d}_{j:03d}", "target": f"g{i + 1:03d}_{j + 1:03d}"}
                      for i, j in extra]
    for graph in (mesh, core_with_chains(1600, 8000)):
        monkeypatch.undo()
        usual = by_id(compute_similarity_positions(graph, projection="spectral")[0])
        _force(monkeypatch, "lanczos")
        lanczos = by_id(compute_similarity_positions(graph, projection="spectral")[0])

        worst = max(abs(a - b) for k in usual for a, b in zip(usual[k], lanczos[k]))
        assert worst < 1e-3, "on a 900-unit map the two solvers disagree"


# ─── Repeated eigenvalues: the second look after the first solve ─

def _repeated_top(n, copies):
    """A diagonal operator whose largest eigenvalue, 1, is held by its first `copies` rows."""
    import scipy.sparse as sp

    values = np.r_[np.ones(copies), np.linspace(0.9, -0.9, n - copies)]
    return sp.diags_array(values).tocsr(), values


def _assert_the_largest_eigenpairs(op, values, w, v):
    k = len(w)
    assert np.allclose(np.sort(w)[::-1], np.sort(values)[::-1][:k], atol=1e-8), w
    assert np.abs(op @ v - v * w).max() < 1e-8, "each column is an eigenvector for its value"
    assert np.allclose(v.T @ v, np.eye(k), atol=1e-8), "copies of a repeated value are distinct"


def _solves(monkeypatch):
    """Records the eigenvalues each solve found: the first solve's, then one per later look."""
    found = []
    real = similarity._eigsh

    def spy(*args, **kwargs):
        w, v = real(*args, **kwargs)
        found.append(w.copy())
        return w, v

    monkeypatch.setattr(similarity, "_eigsh", spy)
    return found


def test_copies_of_a_repeated_eigenvalue_the_first_solve_missed_are_found(monkeypatch):
    n, k = 200, 5
    op, values = _repeated_top(n, 6)
    found = _solves(monkeypatch)

    w, v = similarity._largest(op, k, [f"n{i}" for i in range(n)], 3.0, None)

    _assert_the_largest_eigenpairs(op, values, w, v)
    missed = k - int(np.isclose(found[0], 1.0).sum())
    assert missed > 0, "the first solve kept smaller values in place of copies of 1"
    assert len(found) == 1 + missed + 1, "one look per missed copy, and one that ends it"
    assert np.allclose(np.concatenate(found[1:]), 1.0), \
        "the last look found the sixth copy, which is no larger than what is kept"


@pytest.mark.parametrize("copies", [3, 5])
def test_a_first_solve_that_found_none_of_the_largest_is_replaced_whole(monkeypatch, copies):
    # The only way the second look runs its full length: the first start vector has nothing
    # in the top eigenspace (exact zeros, which a diagonal operator keeps exact), and that
    # space is at least k wide, so every pair the first solve kept is wrong.
    n, k = 200, 3
    op, values = _repeated_top(n, copies)
    real = similarity._start_vector

    def blind_first(ids, salt=0):
        vector = real(ids, salt).copy()
        if salt == 0:
            vector[:copies] = 0.0
        return vector

    monkeypatch.setattr(similarity, "_start_vector", blind_first)
    found = _solves(monkeypatch)

    w, v = similarity._largest(op, k, [f"n{i}" for i in range(n)], 3.0, None)

    assert found[0].max() == pytest.approx(0.9), "the first solve saw no copy of 1"
    assert len(found) == 1 + k and np.allclose(np.concatenate(found[1:]), 1.0), \
        "every one of the k looks found a larger value"
    _assert_the_largest_eigenpairs(op, values, w, v)
    assert np.abs(v[copies:]).max() < 1e-8, "nothing of what the first solve kept is left"


# ─── Running out: an approximate layout and a note, never minutes of work ───

def _unpeelable_ring_lattice(n):
    """Every node tied to its two nearest neighbours each way: no node peels, tiny eigenvalues."""
    return _numbered(n, [(i, (i + d) % n) for i in range(n) for d in (1, 2)])


@pytest.mark.parametrize("starve", ["LANCZOS_RESTARTS", "CG_ITERATIONS"])
def test_a_solver_that_runs_out_hands_over_to_the_approximate_one_and_says_so(monkeypatch, starve):
    if starve == "LANCZOS_RESTARTS":
        graph = _unpeelable_ring_lattice(1600)
        monkeypatch.setattr(similarity, "BAND_SHARE", 10**9)
    else:
        graph = core_with_chains(1600, 8000)
        monkeypatch.setattr(similarity, "DIRECT_CORE_LIMIT", 0)
    monkeypatch.setattr(similarity, starve, 1)
    notes = []

    used = _solvers_used(monkeypatch, graph, notes=notes)

    assert used == ["_approximate"]
    assert len(notes) == 1
    assert "1600 nodes" in notes[0] and "approximate" in notes[0]


def test_an_approximate_layout_is_complete_finite_and_repeatable(monkeypatch):
    graph = _unpeelable_ring_lattice(1600)
    monkeypatch.setattr(similarity, "BAND_SHARE", 10**9)
    monkeypatch.setattr(similarity, "LANCZOS_RESTARTS", 1)

    first, method = compute_similarity_positions(graph, projection="spectral")
    second, _ = compute_similarity_positions(reordered(graph), projection="spectral")

    assert method == "spectral" and len(first) == 1600
    assert all(np.isfinite([p["x"], p["y"]]).all() for p in first)
    assert by_id(first) == by_id(second)


def test_the_approximate_solver_reports_its_true_residual_and_stays_off_the_trivial_vector():
    graph = _unpeelable_ring_lattice(1600)
    ids, adjacency = _adjacency(graph)
    _, laplacian = _reference(graph)
    trivial = np.full((1600, 1), 1 / 40.0)  # every node has four ties
    normalized = adjacency / 4.0

    w, v, residual = similarity._approximate(ids, normalized.tocsr(), 8, trivial)

    assert w.shape == (9,) and v.shape == (1600, 9)
    assert w[0] == 0.0 and np.array_equal(v[:, :1], trivial)
    np.testing.assert_allclose(v.T @ v, np.eye(9), atol=1e-8)
    assert residual == pytest.approx(np.linalg.norm(laplacian @ v - v * w, axis=0).max(), rel=1e-6)
    assert residual < 0.1, "150 block iterations should be well on their way"


def test_a_layout_that_converged_leaves_no_note():
    notes = []

    compute_similarity_positions(core_with_chains(1600, 8000), projection="spectral", notes=notes)

    assert notes == []


def test_a_node_listed_twice_is_placed_once_and_reported_for_each_row():
    graph = irregular(30)
    graph["nodes"].append(dict(graph["nodes"][0]))

    positions, _ = compute_similarity_positions(graph, projection="spectral")

    assert len(positions) == 31
    assert positions[0] == positions[-1]


# ─── Quick ──────────────────────────────────────────────────────

def _timed(graph):
    started = time.perf_counter()
    notes = []
    positions, method = compute_similarity_positions(graph, projection="spectral", notes=notes)
    elapsed = time.perf_counter() - started
    assert len(positions) == len(graph["nodes"]) and method == "spectral"
    assert notes == [], "the layout must be exact, not the approximate fallback"
    return elapsed


def test_10000_nodes_and_50000_edges_are_laid_out_within_the_time_bound():
    # About 64 seconds before the solver was replaced (a median of 179 on a busy machine) and
    # about 0.5 after on that busy machine, 1.4 at worst. The bound is three times the worst.
    rng = np.random.default_rng(1)
    graph = _numbered(10_000, [(a, b) for a, b in rng.integers(0, 10_000, (50_000, 2)) if a != b])

    elapsed = _timed(graph)

    assert elapsed < 5.0, f"took {elapsed:.1f} s"


@pytest.mark.parametrize("name", list(SLOW_SHAPES))
def test_the_slow_shapes_at_50000_nodes_and_250000_edges_are_laid_out_within_the_time_bound(name):
    # These are the shapes Lanczos crawls on: a 50,000-node core with chains ran for four
    # minutes and did not converge. Each must take about 10 seconds or less on a quiet machine;
    # the slowest measured 8.4 on a busy one. The bound is three times the requirement.
    graph = SLOW_SHAPES[name](50_000, 250_000)

    elapsed = _timed(graph)

    assert elapsed < 30.0, f"took {elapsed:.1f} s"


def two_cubes_joined_by_a_strip(n):
    """Two cube meshes joined by a strip three nodes wide and a fifth of the nodes long.

    Built to defeat every exact solver: nothing peels, the cubes make the band too wide to
    store, and the strip puts the smallest eigenvalues too close together for Lanczos.
    """
    side = round((2 * n // 5) ** (1 / 3))
    size = side**3
    cube = [(v, v + step) for v in range(size)
            for step, place in ((side * side, v // (side * side)), (side, v // side % side),
                                (1, v % side)) if place + 1 < side]
    pairs = cube + [(a + size, b + size) for a, b in cube]
    length, first = (n - 2 * size) // 3, 2 * size
    for row in range(3):
        start = first + row * length
        pairs += [(start + i, start + i + 1) for i in range(length - 1)]
        pairs += [(row, start), (size + row, start + length - 1)]
    pairs += [(first + row * length + i, first + (row + 1) * length + i)
              for row in range(2) for i in range(length)]
    return _numbered(first + 3 * length, pairs)


def test_a_shape_no_exact_solver_finishes_is_still_laid_out_quickly_and_says_so():
    # No shape may run for minutes or end in an error. This one exhausts Lanczos, so it is
    # placed by the approximate solver: about 14 seconds on a busy machine, most of it the
    # Lanczos allowance. The bound is three times that.
    graph = two_cubes_joined_by_a_strip(50_000)
    notes = []

    started = time.perf_counter()
    positions, _ = compute_similarity_positions(graph, projection="spectral", notes=notes)
    elapsed = time.perf_counter() - started

    assert len(positions) == len(graph["nodes"])
    assert all(np.isfinite([p["x"], p["y"]]).all() for p in positions)
    assert len(notes) == 1 and "approximate" in notes[0]
    assert elapsed < 45.0, f"took {elapsed:.1f} s"


# ─── The graph as Gephi hands it over ───────────────────────────

def _gexf(n, pairs, weights):
    nodes = "".join(f'<node id="v{i}" label="v{i}"/>' for i in range(n))
    edges = "".join(f'<edge id="{i}" source="v{s}" target="v{t}" weight="{w}"/>'
                    for i, ((s, t), w) in enumerate(zip(pairs, weights)))
    return ('<gexf xmlns="http://gexf.net/1.3" version="1.3"><graph defaultedgetype="undirected">'
            f"<nodes>{nodes}</nodes><edges>{edges}</edges></graph></gexf>")


async def _laid_out(monkeypatch, content, **kwargs):
    """The tool's reply, and the positions it sent to Gephi."""
    import gephi_mcp

    sent = {}

    async def export():
        return {"success": True, "content": content}

    async def request(method, endpoint, params=None, json_data=None, timeout=None):
        if endpoint == "/graph/nodes/positions":
            sent.update({p["id"]: (p["x"], p["y"]) for p in json_data["positions"]})
        return {"success": True}

    monkeypatch.setattr(gephi_mcp, "_export_gexf_inline", export)
    monkeypatch.setattr(gephi_mcp.gephi, "request", request)
    return json.loads(await gephi_mcp.gephi_similarity_layout(**kwargs)), sent


RING = [(i, (i + 1) % 12) for i in range(12)] + [(0, 5), (2, 9), (3, 7)]
UNEVEN = [1.0, 40.0, 2.0] * 5


async def test_the_layout_in_gephi_is_the_embedding_of_the_weighted_graph(monkeypatch):
    out, sent = await _laid_out(monkeypatch, _gexf(12, RING, UNEVEN), projection="spectral")
    assert out["success"] is True

    tie = np.zeros((12, 12))
    for (s, t), w in zip(RING, UNEVEN):
        tie[s, t] = tie[t, s] = w
    root = np.sqrt(tie.sum(axis=1))
    laplacian = np.eye(12) - tie / np.outer(root, root)
    xy = np.array([sent[f"v{i}"] for i in range(12)])
    # Each axis is an eigenvector of the weighted Laplacian, moved and scaled.
    _, vectors = np.linalg.eigh(laplacian)
    for axis in (0, 1):
        assert abs(np.corrcoef(xy[:, axis], vectors[:, axis + 1])[0, 1]) > 1 - 1e-9


async def test_the_role_basis_counts_ties_whatever_they_weigh(monkeypatch):
    _, even = await _laid_out(monkeypatch, _gexf(12, RING, [1.0] * 15), basis="role",
                              projection="pca")
    _, uneven = await _laid_out(monkeypatch, _gexf(12, RING, [0.0, -3.0, 40.0] * 5), basis="role",
                                projection="pca")
    assert even == uneven


async def test_every_node_of_a_large_graph_is_placed(monkeypatch):
    chain = [(i, i + 1) for i in range(1599)]
    out, sent = await _laid_out(monkeypatch, _gexf(1600, chain, [1.0] * 1599),
                                projection="spectral", finish_noverlap=False)
    assert len(sent) == out["nodes_positioned"] == 1600


@pytest.mark.parametrize("weight", ["-1.0", "NaN", "Infinity"])
async def test_a_weight_that_is_no_closeness_is_refused_and_nothing_moves(monkeypatch, weight):
    out, sent = await _laid_out(monkeypatch, _gexf(12, RING, [weight] + [1.0] * 14),
                                projection="spectral")
    assert out["success"] is False and "v0" in out["error"] and 'basis="role"' in out["error"]
    assert sent == {}


def test_a_tie_that_weighs_nothing_draws_nothing_together():
    pairs = [("a", "b"), ("b", "c"), ("c", "d"), ("d", "e"), ("e", "f"), ("a", "c"), ("a", "f")]
    with_tie = _graph("abcdef", pairs, [1, 2, 3, 1, 2, 1, 0])
    without = _graph("abcdef", pairs[:-1], [1, 2, 3, 1, 2, 1])
    assert (compute_similarity_positions(with_tie, projection="spectral")
            == compute_similarity_positions(without, projection="spectral"))
    with pytest.raises(ValueError, match="needs edges"):
        compute_similarity_positions(_graph("abcdef", pairs, [0] * 7), projection="spectral")


def test_role_features_of_a_large_hub_stay_within_a_memory_budget():
    # Two steps from one leaf of a star reach every other leaf: held at once, that is a number
    # for every pair of leaves, 200 MB here and gigabytes at 12,000.
    names = [f"v{i:04d}" for i in range(4000)]
    star = _graph(names, [(names[0], k) for k in names[1:]])
    tracemalloc.start()
    try:
        compute_similarity_positions(star, basis="role", projection="pca")
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 80e6


@pytest.mark.parametrize("budget", [1, 40, 10**9])
def test_role_features_are_the_same_in_blocks_of_any_size(monkeypatch, budget):
    g = irregular(60)
    g["nodes"].append({"key": "alone"})
    ids, tie = similarity._adjacency(g, weighted=False)
    monkeypatch.setattr(similarity, "TWO_STEP_BUDGET", budget)
    table = similarity._role_feature_table(tie)
    linked = (tie.toarray() > 0).astype(int)
    two = linked @ linked
    reach = ((two + linked) > 0) & ~np.eye(len(ids), dtype=bool)
    assert np.allclose(table[:, 4], np.log1p((two * linked).sum(axis=1) / 2))
    assert np.allclose(table[:, 5], np.log1p(reach.sum(axis=1)))
