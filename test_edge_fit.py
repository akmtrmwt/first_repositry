import unittest
import numpy as np
from edge_fit import graph_groups
from site_routes import skeleton_edges


class GraphTests(unittest.TestCase):
    def test_cross_and_standalone(self):
        a = np.zeros((128, 128), bool)
        a[20, 10:31] = True
        a[10:31, 20] = True
        a[10:31, 50] = True
        components, edges = graph_groups(a)
        self.assertEqual(sorted(map(len, components)), [21, 41])
        self.assertEqual(len(edges), 5)
        self.assertFalse(any(20*128+20 in e for e in edges))
        self.assertTrue(any(20*128+10 in e for e in edges))

    def test_cycle_and_diagonal(self):
        a = np.zeros((128, 128), bool)
        a[10:21, [10,20]] = True
        a[[10,20], 10:21] = True
        a[30:41, 30:41] = np.eye(11)
        lines = skeleton_edges(a)
        self.assertEqual(sorted(map(len, lines)), [11, 41])
        self.assertEqual(len(graph_groups(a)[0]), 2)
        self.assertEqual(sum(line[0] == line[-1] for line in lines), 1)
