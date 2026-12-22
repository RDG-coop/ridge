"""0.63.0: the quick unique rows and a mesh's own edges give what np.unique over pairs gave."""

import numpy as np

from ridge_core.background import edges_once, unique_rows


def test_unique_rows_are_numpys_in_the_same_order_negatives_too():
    rng = np.random.default_rng(3)
    pairs = rng.integers(-40, 40, size=(5000, 2))
    rows, count = unique_rows(pairs, return_counts=True)
    want, want_count = np.unique(pairs, axis=0, return_counts=True)
    assert rows.tolist() == want.tolist() and count.tolist() == want_count.tolist()
    assert unique_rows(np.zeros((0, 2), int)).shape == (0, 2)


def test_a_meshs_own_edges():
    tris = np.array([[0, 1, 2], [1, 3, 2]])  # (a square of two triangles: its diagonal shared)
    got = edges_once(np.vstack([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]))
    assert sorted(map(tuple, got.tolist())) == [(0, 1), (0, 2), (1, 3), (2, 3)]
