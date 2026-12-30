"""Audit transfer safety, old length capture and the primary comparison schedule."""
from collections import Counter
import json
from itertools import product
import unittest
from unittest.mock import patch

import guarded as g
import select_trial as s
from independent_tail import PROGRAM

PROFILE = (s.old.HERE/"profile.nova").read_text()


class Select(unittest.TestCase):
    def fallback(self,text):
        before,plan = g.g.emit(text,"scan","fold")
        self.assertTrue(plan)
        for mode in g.MODES:
            with self.subTest(mode=mode):
                self.assertEqual(g.emit(text,"scan",mode),(before,{}))

    def test_refusals(self):
        for before,after in (
                ("s.word_len + 1","s.word_len + 2"),
                ("s.words + 1","s.words + 1\n        s.words = s.words + 1"),
                ("if length > 0","if length / 2 > 0"),
                ("s.last_word = length","s.last_word = length + 1"),
                ("s.last_word = length }","s.last_word = length } else { s.last_word = 0 }"),
                ("s.word_len = 0","s.word_len = s.word_len - 1"),
                ("s.high + 1","s.high + 2"),
                ("s.blanks + 1","s.blanks + byte"),
                ("finish_word(clear_word(s), s.word_len)","finish_word(s, s.word_len)"),
                ("finish_word(clear_word(s), s.word_len)","finish_word(clear_word(s), s.word_len + 1)")):
            with self.subTest(edit=after):
                assert before in PROFILE
                self.fallback(PROFILE.replace(before,after,1))

    def test_changed_parameter_and_location(self):
        text = "\n\n"+PROFILE
        for a,b in (("scan","walk"),("step","visit"),("word_len","streak"),
                    ("extend_word","more"),("clear_word","clear"),("finish_word","save")):
            text = text.replace(a,b)
        for mode in g.MODES:
            code,plan = g.emit(text,"walk",mode)
            info = plan["walk"]["visit"]
            self.assertEqual(info["expanded_calls"],["more","clear","save"])
            self.assertEqual(info["tail_checks"],4)
            self.assertEqual(info["sites"]["streak"],["33:16"])
            self.assertIn(',"overflow","33:16"',code)

    def test_prefix_and_public(self):
        raw = s.sources()[0]
        before = raw["fold"]
        for mode in g.MODES:
            unit = raw[mode]
            self.assertEqual(unit.split("selected != 0;")[0],before.split("selected != 0;")[0])
            self.assertEqual(unit.split("S_Stats fn_start(void) {")[1],
                             before.split("S_Stats fn_start(void) {")[1])
            self.assertEqual([x for x in unit.splitlines() if x.startswith("check(")],
                             [x for x in before.splitlines() if x.startswith("check(")])
            suffix = unit.split("selected != 0;")[1].split("return;")[0]
            self.assertLess(suffix.index("= slot->f_word_len;"),suffix.index("slot->f_word_len = "))
            self.assertEqual(suffix.count("if ("),dict(expanded=6,inner=1,select=0)[mode])

    def test_obligations(self):
        before = g.g.emit(PROGRAM,"walk","fold")[0]
        original = g.Suffix.write
        def omit(self,fn,line,*rest):
            if fn!="advance":
                original(self,fn,line,*rest)
        with patch.object(g.Suffix,"write",omit):
            self.assertEqual(g.emit(PROGRAM,"walk","select"),(before,{}))
        def twice(self,fn,line,*rest):
            original(self,fn,line,*rest)
            if fn=="advance":
                original(self,fn,line,*rest)
        with patch.object(g.Suffix,"write",twice):
            self.assertEqual(g.emit(PROGRAM,"walk","inner"),(before,{}))

    def test_schedule(self):
        with s.study(),s.prev.study():
            for seed in s.SEEDS:
                seen,visits = Counter(),set()
                for actual,i,cc,p,a,n,d in s.ct.schedule(seed):
                    assert actual==seed and d in ("AB","BA") and 0<=i<144
                    seen[i//8,cc,p,a,n,d] += 1
                    visits.add((i,cc,p,a,n))
                self.assertEqual(len(visits),17856)
                self.assertEqual(len(seen),4464)
                self.assertEqual(set(seen.values()),{4})
                for cc in s.base.CC:
                    orders = [n for _,c,_,_,n in s.ct.matrix.orders(seed) if c==cc]
                    self.assertEqual(Counter((i%6,n) for i,n in enumerate(orders)),
                                     Counter(product(range(6),s.NOVA)))
                    adjacent = [(a,n) for i,(a,n) in enumerate(zip(orders,orders[1:])) if i%6!=5]
                    self.assertEqual(Counter(adjacent),Counter((a,n) for a in s.NOVA for n in s.NOVA if a!=n))

    def test_archive(self):
        with s.study(),s.prev.study():
            _,refs = s.prev.checked()
        def rows(path):
            return list(map(json.loads,path.read_text().splitlines()))
        checks = rows(g.HERE/"boundaries.jsonl")
        prior = rows(s.GROUP/"boundaries.jsonl")[0]
        for r,(cc,san,n) in zip(checks,product(s.base.CC,(False,True),g.MODES),strict=True):
            self.assertEqual((r["name"],r["cc"],r["san"]),(n,cc,san))
            self.assertEqual(r["source"],refs[cc,n]["source"])
            for k in ("feed","reply","cases","public","owner"):
                self.assertEqual(r[k],prior[k])
            self.assertEqual([t["pos"] for t in r["refusals"]],["30:36","31:18","71:19","86:45","87:31"])
        data = json.loads((g.HERE/"audit.json").read_text())
        self.assertEqual((data["cases"],data["builds"],data["refusals"]),(1757,16,18))
        for row,k in zip(rows(g.HERE/"assembly.jsonl"),product(s.base.CC,s.NOVA),strict=True):
            self.assertEqual((row["cc"],row["name"]),k)
            self.assertEqual(row["object"],refs[k]["object"])
            self.assertEqual(row["conditional"],sum(row["jumps"].values()))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    unittest.main()
