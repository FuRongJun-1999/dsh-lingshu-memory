"""Guard the generated capability tri-state table against drift."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.capability_tri_state import OUT, classify, load, render


class CapabilityTriStateTests(unittest.TestCase):
    def test_document_matches_generator(self):
        self.assertEqual(OUT.read_text(encoding='utf-8'), render())

    def test_counts_match_graph(self):
        capabilities = load()
        graph = json.loads((ROOT / 'spec' / 'capability_graph.json').read_text(encoding='utf-8'))
        self.assertEqual(len(capabilities), len(graph['capabilities']))
        for capability in capabilities:
            self.assertIn(capability['state'], ('isolated', 'dependency'))

    def test_dependency_entries_have_no_standalone_file(self):
        for capability in load():
            entry, entry_exists, implementations, _covered = classify(capability)
            if capability['state'] == 'dependency':
                self.assertFalse(entry_exists, 'dependency capability must not claim a standalone entry: ' + capability['id'])
                self.assertTrue(implementations, 'dependency capability must list implementations: ' + capability['id'])


if __name__ == '__main__':
    unittest.main()