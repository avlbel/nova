"""A failed literal cannot be followed by a viable closing quote in this row."""

from unittest import TestCase
from unittest.mock import patch

import syntax01 as syntax


class QuoteTail(TestCase):
    def test_positions_and_reset(self):
        self.assertEqual(
            syntax.Parser('"a\\"b\\"//note\r\n"x\\""').items,
            [
                ('"', "1:1"),
                ("a", "1:2"),
                ("\\", "1:3"),
                ('"', "1:4"),
                ("b", "1:5"),
                ("\\", "1:6"),
                ('"', "1:7"),
                ("\n", "1:14"),
                ('"x\\""', "2:1"),
                ("\n", "2:6"),
                ("", "EOF"),
            ],
        )
        self.assertEqual(
            syntax.Parser('"a\\"b" + "c\\\\"').items,
            [
                ('"a\\"b"', "1:1"),
                ("+", "1:8"),
                ('"c\\\\"', "1:10"),
                ("\n", "1:15"),
                ("", "EOF"),
            ],
        )
        self.assertEqual(syntax.Parser('//"\\"').items, [("\n", "1:6"), ("", "EOF")])
        self.assertEqual(
            syntax.Parser('"\\"//"\\"').items,
            [
                ('"\\"//"', "1:1"),
                ("\\", "1:7"),
                ('"', "1:8"),
                ("\n", "1:9"),
                ("", "EOF"),
            ],
        )

    def test_only_one_failed_opener(self):
        # Count failed openings scanned by the full regex. No time-based assertion.
        original = syntax.tokens
        failed = []

        class Count:
            @staticmethod
            def finditer(row):
                for match in original.finditer(row):
                    if match[0] == '"':
                        failed.append(match.start())
                    yield match

        with patch.object(syntax, "tokens", Count):
            stream = syntax.Parser('"" "' + '\\"' * 128).items
        self.assertEqual(len(stream), 260)
        self.assertEqual(failed, [3])
