"""Presentation and round-trip controls, independent of participant solutions."""
from itertools import permutations
import unittest

from present import edit
from present import DENIED, TASKS, drafts, pack, response, seats
from common import NAMES


class Groups(unittest.TestCase):
    def test_exact(self):
        for names in permutations("acd"):
            common = "общий фрагмент\n\n  \r\n" * 7
            subset = "with one equality only\n"*6
            items = {k:common+(subset if k!="c" else "0\n"*6)+k+" \r\n"+common for k in names}
            wire = pack.encode(items)
            self.assertTrue(wire)
            self.assertIn("@*\n",wire)
            self.assertIn("@"+"".join(k for k in names if k!="c")+"\n",wire)
            self.assertEqual(items,pack.decode(names,wire))

    def test_recover_tail(self):
        suffix = "значение\n"*9
        items = {"h":"\na\n"+suffix,"d":"д\n"+suffix}
        self.assertEqual(items,pack.decode("hd",pack.encode(items)))

    def test_no_read_leak(self):
        for setup in seats().values():
            for task in TASKS:
                order = setup["keys"][task]
                texts = drafts.complete(task,drafts.blocks(task))
                log = [dict(args=["card"],text="ok")]
                for k,i in zip(NAMES,order):
                    self.assertEqual(response(None,task,setup,log,["read",k]), k+"\n"+texts[i])
                for keys in ("aa","x","aX",""):
                    self.assertEqual(response(None,task,setup,log,["read",*keys]),DENIED)
                for keys in ("hab","ged","gfedcba","cdhaefgb"):
                    mapping = {k:texts[order[NAMES.index(k)]] for k in keys}
                    got=response(None,task,setup,log,["read",*keys])
                    if got.startswith("@"):
                        self.assertTrue(setup["packed"])
                        self.assertEqual(pack.decode(keys,got),mapping)
                    else:
                        self.assertEqual(got,"\n".join(k+"\n"+v for k,v in mapping.items()))

    def test_second_card(self):
        from present import NOTICE
        from grade import unpacked
        setup=next(s for s in seats().values() if s["packed"])
        log=[dict(task="E",args=["card"],start_ns=1,end_ns=1,text=reply)
             for reply in ("card\n"+NOTICE,DENIED)]
        price=unpacked(setup,"E",log,len)
        self.assertEqual(price["received"],4+len(DENIED))
        self.assertEqual(price["denied"],1)
        self.assertEqual(price["interrupted"],1)

    def test_after_first(self):
        for task in TASKS:
            setup=next(s for s in seats().values() if s["packed"])
            order=setup["keys"][task]
            j=drafts.FAILED[task][0]
            key=NAMES[order.index(j)]
            code=key+":"+"|".join(drafts.reference(task,j))
            log=[dict(args=["card"],text="ok"),dict(args=["first",code],text="ok")]
            keys=[key]+[k for k in NAMES if k!=key]
            texts=drafts.complete(task,edit.patch(task,order,code))
            wire=response(None,task,setup,log,["read",*keys])
            got=pack.decode(keys,wire)
            self.assertEqual(got,{k:texts[order[NAMES.index(k)]] for k in keys})
            self.assertIn("let old=",got[key])


if __name__=="__main__":
    unittest.main()
