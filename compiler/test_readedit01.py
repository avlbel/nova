"""Replay paired edit requests without the tokenizer, toolchains or a trusted seed."""
from pathlib import Path
import shutil
import subprocess as sp
import sys
import unittest


HERE = Path(__file__).resolve().parent/"trials/readpacks/edit"


@unittest.skipUnless(shutil.which("diff"), "requires GNU diff")
class EditPairs(unittest.TestCase):
    def invoke(self, script):
        p = sp.run([sys.executable,"-BS","-c",script],cwd=HERE,text=True,
                   capture_output=True,timeout=45)
        self.assertEqual(p.returncode,0,p.stderr)

    def test_roundtrip(self):
        self.invoke(r"""
from submissions import replay
from speed import results
table = replay()
assert len(table)==32 and all(r['first']==r['final'] for r in table)
scores = results()
assert len(scores)==8
for primary, strong in scores.values():
    assert primary[0]<=1.10<strong[0] and primary[1]<=32768
""")

    def test_commands(self):
        self.invoke(r"""
from play import DENIED, DONE, position, response
history = []
def send(args):
    reply = response('s00',history,args,lambda text:'0')
    history.append(dict(args=args,text=reply))
    return reply
assert send(['old'])==DENIED
assert send(['card'])!=DENIED
assert send(['final','same'])==DENIED
for text in ['x%m','u(v)%m','u+v%m','u**3%m','u*12%m','u;v%m','u\x00%m','u'*68+'%m']:
    assert send(['first',text])==DENIED
assert send(['old'])!=send(['new'])
assert send(['first','(u+v*3)%m'])=='0'
assert send(['first','u%m'])==DENIED
assert send(['final','same'])==DONE
assert position(history)==('card',1,None)
""")
