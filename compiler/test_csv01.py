"""Small regressions that require only Python and a C11 compiler."""

import json
import random
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import test_nova01
from nova01 import Compiler
from versus_c.csv import bench

SOURCE = bench.SOURCE.read_text()
FUNCTIONS = SOURCE.split("fn main()")[0]


class CsvTests(unittest.TestCase):
    execute = test_nova01.Test01.execute
    reject = test_nova01.Test01.reject

    def test_example(self):
        self.execute(SOURCE, cap=256)

    def test_append_last(self):
        self.execute(
            test_nova01.wrap("""
            var a = Array<String>()
            a.push("left")
            a.push("")
            a.append_last("я")
            a.append_last("")
            a.append_last(a[1])
            if a.len != 2 || a[0] != "left" || a[1] != "яя" { return 1 }
            a.truncate(1)
            a.append_last("!")
            if a[0] != "left!" { return 2 }
            return 0
        """),
            cap=8,
        )
        self.execute(
            test_nova01.wrap('var a=Array<String>()\na.append_last("")\nreturn 0'),
            "append_last on empty array",
        )
        self.execute(
            test_nova01.wrap(
                'var a=Array<String>()\na.push("猫")\na.append_last("я")\nreturn 0'
            ),
            "stack capacity",
            cap=4,
        )

    def test_append_types_and_lifetime(self):
        for body, msg in [
            ('let a=Array<String>()\na.append_last("x")', "E_MUT"),
            ("var a=Array<i32>()\na.append_last(1)", "unknown method"),
            ("var a=Array<String>()\na.append_last(2)", "E_TYPE"),
            (
                'var a=Array<String>()\na.push("x")\nlet s=a[0]\na.append_last("y")\nlet n=s.len',
                "E_BORROW",
            ),
        ]:
            with self.subTest(body=body):
                self.reject(test_nova01.wrap(body + "\nreturn 0"), msg)
        comp = Compiler(SOURCE)
        comp.build()
        self.assertEqual(comp.info["parse_csv"]["writes"], ["ends", "fields"])

    def test_search_and_split(self):
        tests = [
            ("", ""),
            ("", "abc"),
            ("ab", "long"),
            ("🌿\0🌿\0", "🌿\0"),
            ("aaa", "aa"),
            ("Москва🌿a", "🌿"),
            ("🇫🇷🤝e\u0301", "e\u0301"),
            ("a猫猫b猫", "猫"),
        ]
        rng = random.Random(277)
        alphabet = "аб,中😀a\0"
        for _ in range(24):
            text = "".join(rng.choices(alphabet, k=rng.randrange(16)))
            tests.append((text, "".join(rng.choices(alphabet, k=rng.randrange(1, 4)))))
        lines = []
        for text, sep in tests:
            args = f"{json.dumps(text)}, {json.dumps(sep)}"
            pos = text.find(sep)
            pos = len(text) if pos < 0 else pos
            parts = text.split(sep) if sep else [text]
            lines.extend(
                [
                    "if true {",
                    f"if find({args}) != {pos} {{ return 1 }}",
                    f"if find_bytes({args}) != {len(text[:pos].encode())} {{ return 2 }}",
                    f"let fields=split({args})",
                    f"if fields.len != {len(parts)} {{ return 3 }}",
                ]
            )
            lines.extend(
                f"if fields[{i}] != {json.dumps(part)} {{ return 4 }}"
                for i, part in enumerate(parts)
            )
            lines.append("}")
        self.execute(
            FUNCTIONS + test_nova01.wrap("\n".join(lines) + "\nreturn 0"), cap=128
        )

    def test_reuse_after_error(self):
        self.execute(
            FUNCTIONS
            + test_nova01.wrap(r"""
            var fields=Array<String>()
            var rows=Array<usize>()
            if !parse_csv("a,b", &mut fields, &mut rows) { return 1 }
            if parse_csv("a\nb,\"broken", &mut fields, &mut rows) { return 2 }
            if fields.len != 0 || rows.len != 0 { return 3 }
            if !parse_csv("x,", &mut fields, &mut rows) { return 4 }
            if fields.len != 2 || fields[0] != "x" || fields[1] != "" { return 5 }
            if rows.len != 1 || rows[0] != 2 { return 6 }
            return 0
        """),
            cap=20,
        )

    def test_csv_oracle(self):
        with TemporaryDirectory() as d:
            bench.verify(bench.build(Path(d), nova_only=True))
