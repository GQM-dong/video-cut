import unittest

import numpy as np

from camera import associate, observations, plan
from export import commands
from fancam import make_views


def dancer(x, y=140):
    return {"box": [x - 90, y - 60, x + 90, y + 120],
            "center": [x, y], "score": .92,
            "pose": [[x, y - 45, .92]] * 5 + [[x-10, y, .92], [x+10, y, .92]] * 5
            + [[x - 20, y + 110, .92], [x + 20, y + 110, .92]]}


class CameraTests(unittest.TestCase):
    def test_reorder_missing_and_no_duplicates(self):
        samples = [[dancer(310), dancer(150)], [dancer(140)], [dancer(135), dancer(305)]]
        anchor, tracks = associate(samples, 8)
        self.assertEqual(anchor, 0)
        self.assertEqual(tracks[0][1]["center"][0], 140)
        self.assertIsNone(tracks[1][1])
        self.assertEqual(observations(tracks[1])[1, 4], 307.5)

    def test_no_subject_and_bad_count(self):
        with self.assertRaises(ValueError):
            associate([[], []], 8)
        with self.assertRaises(ValueError):
            associate([[dancer(100)]], 8, 2)

    def test_twelve_stationary_dancers(self):
        people = [dancer(130 + i * 140) for i in range(12)]
        _, tracks = associate([people, people[::-1], people], 8)
        self.assertEqual(len(tracks), 12)
        for track in tracks:
            for mode, ratio in [("full", .75), ("close", 9/16)]:
                view = plan(observations(track), 8, 1920, 1080, mode)
                self.assertEqual(view["w"]/view["h"], ratio)
                self.assertEqual(view["xy"][0], view["xy"][-1])

    def test_edge_and_movement(self):
        obs = observations([dancer(i) for i in range(0, 640, 5)])
        for mode in ("full", "close"):
            view = plan(obs, 30, 640, 360, mode)
            xy = np.array(view["xy"])
            self.assertTrue(np.all(xy >= 0))
            self.assertTrue(np.all(xy + [view["w"], view["h"]] <= [640, 360]))
            self.assertGreater(xy[-1, 0], xy[0, 0] + 200)
            self.assertLess(np.abs(np.diff(xy, axis=0)).max(), 9)

    def test_invalid_edits(self):
        opts = {"id": 1, "mode": "full"}
        for choices in [[], [opts, opts], [dict(opts, zoom=float("nan"))], [dict(opts, id=0)]]:
            with self.assertRaises(ValueError):
                make_views([observations([dancer(130)])], {"width": 640, "height": 360}, 8, choices)

    def test_command_interpolation(self):
        views = [{"xy": [[0, 30], [20, 30]]}, {"xy": [[10, 12], [10, 16]]}]
        lines = list(commands(views, {"duration": 1, "fps": 4}, 2))
        self.assertEqual(len(lines), 2)
        self.assertIn("crop@d0 x 10, crop@d1 y 14", lines[0])
        self.assertIn("crop@d0 x 20, crop@d1 y 16", lines[1])


if __name__ == "__main__":
    unittest.main()
