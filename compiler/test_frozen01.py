"""Archived inputs are available only to replays of frozen inventories."""

from pathlib import Path
import unittest
from unittest.mock import patch


class FrozenSources(unittest.TestCase):
    def test_existing_sources_need_no_git(self):
        from versus_c.frozen import source

        name = "examples/v01/compact.nova"
        with patch("subprocess.check_output", side_effect=AssertionError):
            self.assertEqual(source(name), (Path(__file__).parent / name).read_text())
            self.assertEqual(source("assembly/a", {"assembly/a": "body"}), "body")
            with self.assertRaises(FileNotFoundError):
                source("examples/missing.nova")
            with self.assertRaises(KeyError):
                source("assembly/b", {})

    def test_replay_uses_pinned_blob_even_if_name_reused(self):
        from versus_c.frozen import source

        name = "examples/call.nova"
        with patch("subprocess.check_output", return_value=b"old\n") as git:
            self.assertEqual(source(name, {name: "new"}), "old\n")
            self.assertRegex(
                git.call_args.args[0][-1],
                r"^[0-9a-f]{40}:compiler/examples/call\.nova$",
            )
        with patch("subprocess.check_output", side_effect=FileNotFoundError):
            with self.assertRaisesRegex(
                RuntimeError, "git fetch origin archive/graph-prototype"
            ):
                source(name)
