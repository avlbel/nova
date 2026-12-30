"""Small rejection tests for the two controls; needs no native toolchain."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import apart
import histogram as hc
from stack_moves import loops, parse, stack_ops, transform


class Controls(unittest.TestCase):
    def test_source_guards(self):
        src = hc.sources()
        for name in hc.BASE:
            with self.assertRaises(AssertionError):
                hc.histogram(src[name].replace("s->digits +=", "s->digits -="))
            with self.assertRaises(AssertionError):
                transform(src["hist_"+name].replace("++s->hist[", "--s->hist["), True)
            self.assertIn("size_t hist[6] = {0}", transform(src["hist_"+name], True))
            self.assertIn("blanks, unused, high;", transform(src[name], False))

    def test_cycle_omits_setup_and_exit(self):
        code = parse("""0 <profile>:
  0: vmovups XMMWORD PTR [rsp],xmm0
  4: inc QWORD PTR [rsp+rax*8]
  8: jne 4 <profile+0x4>
  c: vmovups xmm0,XMMWORD PTR [rsp]
  f: ret""")
        self.assertEqual(loops(code), {4,8})
        self.assertFalse(stack_ops(code)["wide"])
        self.assertEqual(len(stack_ops(code)["indexed"]), 1)
        code[8] = ("jne", "0 <profile>")
        self.assertEqual(len(stack_ops(code)["wide"]), 1)
        code[8] = ("jmp", "rdi")
        with self.assertRaises(AssertionError):
            loops(code)

    def test_untracked_address(self):
        code = {0:("vmovups","xmm0,XMMWORD PTR [rdi]"), 4:("jmp","0 <profile>")}
        with self.assertRaises(AssertionError):
            stack_ops(code)
        code[0] = ("lea", "rdi,[rsp+0x18]")
        with self.assertRaises((AssertionError, KeyError)):
            stack_ops(code)

    def test_isolation(self):
        original = hc.ALL, hc.inc.BASE, hc.SEEDS, hc.CHECKS, hc.checked
        with apart.study():
            self.assertEqual(hc.inc.BASE, apart.NAMES)
            for seed in hc.SEEDS:
                items = list(hc.schedule(seed))
                self.assertEqual(len(items), 1024)
                self.assertEqual({line[2:6] for line in items}, set(apart.groups()))
                self.assertTrue(all(line[0] == seed for line in items))
        self.assertEqual(original, (hc.ALL, hc.inc.BASE, hc.SEEDS, hc.CHECKS, hc.checked))

    def test_reject_stale_codegen(self):
        entries = list(map(json.loads, apart.CHECKS.read_text().splitlines()))
        next(r for r in entries if r["name"] == "apart_value")["source"] = "stale"
        with TemporaryDirectory() as work:
            path = Path(work)/"checks"
            path.write_text("".join(json.dumps(r)+"\n" for r in entries))
            with patch.object(apart, "CHECKS", path), self.assertRaises(AssertionError):
                apart.inputs()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
