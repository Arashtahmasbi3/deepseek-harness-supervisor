"""آزمون‌های خودِ مدل MBT: خوش‌فرمی، دسترسی‌پذیری و پوشش."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mbt import model  # noqa: E402


class TestGuiModel(unittest.TestCase):
    def test_transitions_reference_defined_states(self):
        for t in model.GUI_TRANSITIONS:
            self.assertIn(t["src"], model.GUI_STATES, t)
            self.assertIn(t["dst"], model.GUI_STATES, t)

    def test_all_states_reachable(self):
        self.assertEqual(model.reachable(model.GUI_INITIAL, model.GUI_TRANSITIONS), set(model.GUI_STATES))

    def test_transition_coverage_covers_everything(self):
        paths = model.transition_coverage_paths(model.GUI_INITIAL, model.GUI_STATES, model.GUI_TRANSITIONS)
        covered = {t["id"] for path in paths for t in path}
        self.assertEqual(covered, {t["id"] for t in model.GUI_TRANSITIONS})

    def test_random_walk_is_valid(self):
        walk = model.random_walk(model.GUI_INITIAL, model.GUI_TRANSITIONS, 20, seed=7)
        current = model.GUI_INITIAL
        for t in walk:
            self.assertEqual(t["src"], current, f"walk left state {current} via {t['id']}")
            current = t["dst"]


class TestSupervisorModel(unittest.TestCase):
    def test_transitions_reference_defined_states(self):
        for t in model.SUP_TRANSITIONS:
            self.assertIn(t["src"], model.SUP_STATES, t)
            self.assertIn(t["dst"], model.SUP_STATES, t)

    def test_all_states_reachable(self):
        self.assertEqual(model.reachable(model.SUP_INITIAL, model.SUP_TRANSITIONS), set(model.SUP_STATES))

    def test_transition_coverage_covers_everything(self):
        paths = model.transition_coverage_paths(model.SUP_INITIAL, model.SUP_STATES, model.SUP_TRANSITIONS)
        covered = {t["id"] for path in paths for t in path}
        self.assertEqual(covered, {t["id"] for t in model.SUP_TRANSITIONS})


if __name__ == "__main__":
    unittest.main(verbosity=2)
