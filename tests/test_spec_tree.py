import hashlib
import json
import tempfile
from pathlib import Path
import unittest
from scripts.spec_tree import compare


class SpecLocationTests(unittest.TestCase):
    """spec/core.json must be findable from an installed copy, not only the repo."""

    def test_repository_layout_is_preferred(self):
        import framework.spec as spec
        self.assertEqual(spec.spec_dir().name, "spec")
        self.assertTrue((spec.spec_dir() / "core.json").is_file())

    def test_share_layout_is_found_when_the_repo_copy_is_absent(self):
        import framework.spec as spec
        with tempfile.TemporaryDirectory() as tmp:
            share = Path(tmp) / "share" / "lingshu-memory" / "spec"
            share.mkdir(parents=True)
            (share / "core.json").write_text("{}", encoding="utf-8")
            saved = spec.ROOT
            try:
                spec.ROOT = Path(tmp)
                self.assertEqual(spec.spec_dir(), share)
            finally:
                spec.ROOT = saved


class SpecTreeTests(unittest.TestCase):
    def test_change_add_remove_reported_separately_without_refreezing(self):
        # Independent known SHA-256 of the three bytes abc.
        digest = 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'
        lock = dict(format=2,algorithm='sha256-bytes',reason='fixture',files={'nested/spec.json':digest})
        clean = dict(added=[],missing=[],changed=[])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/'spec'; (root/'nested').mkdir(parents=True)
            history = Path(tmp)/'history'; history.mkdir()
            self.archive_previous(history, lock)
            p=root/'nested/spec.json'; p.write_bytes(b'abc')
            self.assertEqual(compare(root, lock, history=history),clean)
            p.write_bytes(b'abc\n'); self.assertEqual(compare(root, lock, history=history),dict(clean,changed=['nested/spec.json']))
            p.write_bytes(b'abc'); new=root/'extra.txt'; new.write_bytes(b'abc')
            self.assertEqual(compare(root, lock, history=history),dict(clean,added=['extra.txt']))
            p.unlink(); self.assertEqual(compare(root, lock, history=history),dict(clean,added=['extra.txt'],missing=['nested/spec.json']))
            p.write_bytes(b'abc'); new.unlink(); self.assertEqual(compare(root, lock, history=history),clean)
        self.assertEqual(lock['files'],{'nested/spec.json':digest})

    def archive_previous(self, history, lock):
        previous = dict(lock, format=1)
        previous.pop('previous_sha256', None)
        raw = json.dumps(previous).encode('utf-8')
        digest = hashlib.sha256(raw).hexdigest()
        lock['previous_sha256'] = digest
        path = history/(digest + '.json')
        path.write_bytes(raw)
        return path

    def test_missing_corrupt_or_unverifiable_predecessor_cannot_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/'spec'; root.mkdir()
            history = Path(tmp)/'history'; history.mkdir()
            raw = b'fixture'
            (root/'x.json').write_bytes(raw)
            lock = dict(format=2, algorithm='sha256-bytes', reason='fixture',
                        files={'x.json': hashlib.sha256(raw).hexdigest()})
            path = self.archive_previous(history, lock)
            older = path.read_bytes()
            middle = json.dumps(lock).encode('utf-8')
            middle_sha = hashlib.sha256(middle).hexdigest()
            (history/(middle_sha + '.json')).write_bytes(middle)
            lock['previous_sha256'] = middle_sha
            self.assertFalse(any(compare(root, lock, history=history).values()))
            with self.assertRaisesRegex(ValueError, 'invalid spec tree lock'):
                compare(root, json.loads(older), history=history)
            path.unlink()
            with self.assertRaises(FileNotFoundError):
                compare(root, lock, history=history)
            path.write_bytes(older + b' ')
            with self.assertRaisesRegex(ValueError, 'history digest mismatch'):
                compare(root, lock, history=history)
            path.write_bytes(older)
            self.assertFalse(any(compare(root, lock, history=history).values()))
