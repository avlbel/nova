"""An explicit budget for copies and saved scalars, independent of graph depth."""
from pathlib import Path
import unittest

from check_passing import PROGRAM, choose, compile_nova
from wide import module


class Budget(unittest.TestCase):
    def test_default_refusal(self):
        compiler, stock = compile_nova(module(1024,25))
        for level in range(2):
            self.assertTrue(choose(compiler,stock,"run",levels=level)==(stock, {}))

    def boundary(self, text, cost):
        compiler, stock = compile_nova(text)
        for level in range(2):
            def candidate(**options):
                return choose(compiler, stock, "run", levels=level, **options)
            accepted = candidate(snapshot_words=cost)
            self.assertTrue(accepted[1] and accepted[0] != stock)
            self.assertTrue(candidate(snapshot_words=cost-1) == (stock, {}))
            self.assertTrue(candidate() == (accepted if cost<=2048 else (stock, {})))

    def test_sizes(self):
        for width,calls in ((3,1),(3,21),(128,17),(128,18),(128,61),(512,21),(1024,25)):
            self.boundary(module(width,calls),width*(calls-1))

    def test_mixed_fields(self):
        self.boundary(PROGRAM, 6+3)
        self.boundary(Path(__file__).with_name("mixed.nova").read_text(), 12+3*5)
        self.boundary(module(3,5).replace("x.f0 + d","x.f0"), 4)

    def test_entire_graph(self):
        text = module(5,2)
        source = text[text.index("fn step"):text.index("fn run")].replace("fn step","fn middle")
        text = text.replace("fn step",source+"fn step").replace(
            "return g(g(x, x.f0 + d), x.f0 + d)\n}\nfn run",
            "return g(middle(x, d), x.f0 + d)\n}\nfn run")
        self.assertIn("return g(middle(",text)
        self.boundary(text, 10)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
