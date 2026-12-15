"""Termux Python 3.14 compatibility: no os.link, safe immutable publication."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from tools import dqp_unattended_controller as c

class PortablePublicationTests(unittest.TestCase):
    def test_without_link_create_replay_and_conflict(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d)/"evidence.json"
            with patch.object(c.os, "link", side_effect=AttributeError("os.link unavailable"), create=True):
                try:
                    c.immutable(target, b"accepted")
                except AttributeError as exc:
                    self.fail("Termux publication must work without os.link: "+str(exc))
                c.immutable(target, b"accepted")
                with self.assertRaises(FileExistsError):
                    c.immutable(target, b"conflicting")
            self.assertEqual(target.read_bytes(), b"accepted")
            self.assertEqual(list(Path(d).iterdir()), [target])

    def test_stale_publication_lock_preserves_existing_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d)/"evidence.json"
            lock = Path(d)/".evidence.json.publish.lock"
            lock.write_bytes(b"interrupted")
            with self.assertRaises(RuntimeError):
                c.immutable(target, b"new")
            self.assertFalse(target.exists())
            self.assertEqual(lock.read_bytes(), b"interrupted")

    def test_interrupted_rename_never_publishes_partial_file(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d)/"evidence.json"
            with patch.object(c.os,"replace",side_effect=OSError("interrupted")):
                with self.assertRaises(OSError):
                    c.immutable(target,b"whole")
            self.assertFalse(target.exists())
            self.assertEqual(list(Path(d).iterdir()),[])
