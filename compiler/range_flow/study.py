"""Small, pure, signed expression IR. All inputs are already validated."""
import ast
import csv
import ctypes as ct
import hashlib
import itertools
from pathlib import Path
import random
import statistics
import subprocess
import tempfile
import time

E, D = (0, 7), (0, 3)
# label, input energy, predicate for entering the write, expression, target
cases = [
    ('subtract', E, '', 'e-d', E),
    ('guard', E, 'e>=d', 'e-d', E),
    ('wrong_guard', E, 'e>=1', 'e-d', E),
    ('world_zero', E, 'e!=1', 'e-1', E),
    ('world_live', (1,7), 'e!=1', 'e-1', (1,7)),
    ('world_fix', E, 'e>=1', 'e-1', E),
    ('heal', E, '', 'e+d', E),
    ('heal_guard', E, 'e<=4', 'e+d', E),
    ('scale', E, '', 'e*2+d', (0,17)),
    ('level', E, '', '(e+d)%8', E),
    ('bad_high', E, '', 'e+8', E),
    ('bad_low', E, '', 'd-4', E),
    ('cancel', E, '', '(e+d)-d', E),
    ('correlated', E, '', 'e-e', E),
    ('world_step', (0,4095), '', '(e+(d%5+2))%4096', (0,4095)),
]

def infer(node, env, fact):
    if isinstance(node, ast.Name):
        return env[node.id]
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value, node.value
    if not isinstance(node, ast.BinOp):
        raise ValueError(node)
    a,b = infer(node.left, env, fact)
    c,d = infer(node.right, env, fact)
    if isinstance(node.op, ast.Add):
        return a+c,b+d
    if isinstance(node.op, ast.Sub):
        lo = a-d
        if fact and ast.unparse(node.left)=='e' and ast.unparse(node.right)=='d':
            lo = max(lo, 0)
        return lo,b-c
    if isinstance(node.op, ast.Mult):
        p = a*c,a*d,b*c,b*d
        return min(p),max(p)
    if isinstance(node.op, ast.Mod) and a>=0 and c==d and c>0:
        return 0,min(b,c-1)
    raise ValueError(node)

def analyze(case, flow):
    name,(a,b),pred,expr,(low,high) = case
    damage = E if name=='world_step' else D
    if flow:
        if pred=='e>=1':
            a=max(a,1)
        elif pred=='e<=4':
            b=min(b,4)
        elif pred=='e!=1':
            if a==1:
                a+=1
            if b==1:
                b-=1
        elif pred not in ('','e>=d'):
            raise ValueError(pred)
    if a>b:
        raise ValueError('empty branch')
    lo,hi=infer(ast.parse(expr,mode='eval').body,dict(e=(a,b),d=damage),
                flow and pred=='e>=d')
    kind = ('safe' if low<=lo and hi<=high else
            'reject' if hi<low or lo>high else 'check')
    return lo,hi,kind

def emit(case, mode):
    name,_,pred,expr,(low,high) = case
    lo,hi,kind = analyze(case,True)
    if kind=='reject':
        raise ValueError('impossible write')
    if mode=='manual':
        return {'guard':'if (e<d) continue; out[i]=e-d;',
                'subtract':'if (e<d) { errors++; continue; } out[i]=e-d;'}[name]
    branch = f'if (!({pred})) continue;' if pred else ''
    test = ''
    if kind=='check' or mode=='always':
        test=f'if (v<{low} || v>{high}) {{ errors++; continue; }}'
    if mode=='partial' and kind=='check':
        tests=[]
        if lo<low:
            # Pure signed subtraction in our small domain cannot overflow.
            op=ast.parse(expr,mode='eval').body
            if low==0 and isinstance(op,ast.BinOp) and isinstance(op.op,ast.Sub) and ast.dump(op.left)!=ast.dump(op.right):
                tests.append(f'({ast.unparse(op.left)})<({ast.unparse(op.right)})')
            else:
                tests.append(f'v<{low}')
        if hi>high:
            tests.append(f'v>{high}')
        test=f"if ({' || '.join(tests)}) {{ errors++; continue; }}"
    return f'{branch} int v={expr}; {test} out[i]=v;'

def build(tmp,case,mode):
    path = tmp/(case[0]+mode)
    code = """
    #include <stdint.h>
    int kernel(const uint16_t *restrict x, const uint16_t *restrict y,
               uint16_t *restrict out, int n) {
        int errors=0;
        for(int i=0;i<n;++i) {
            int e=x[i], d=y[i];
            (void)d;
            BODY
        }
        return errors;
    }""".replace('BODY',emit(case,mode))
    subprocess.run(['gcc','-O3','-march=native','-Wall','-Werror','-shared',
                    '-fPIC','-x','c','-','-o',str(path)],input=code.encode(),check=True)
    subprocess.run(['objcopy','--dump-section','.text='+str(path)+'.bin',str(path)],check=True)
    digest=hashlib.sha256(Path(str(path)+'.bin').read_bytes()).hexdigest()
    fn=ct.CDLL(str(path)).kernel
    fn.argtypes=[ct.POINTER(ct.c_uint16)]*3+[ct.c_int]
    return fn,digest

def verify(tmp):
    with open('proofs.csv','w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow('name,energy,condition,expr,target,plain,flow,lo,hi,actual_min,actual_max,writes,invalid'.split(','))
        for case in cases:
            name,(a,b),pred,expr,(l,h)=case
            pairs=list(itertools.product(range(a,b+1),range(8 if name=='world_step' else 4)))
            expected=[]
            values=[]
            for e,d in pairs:
                # Only evaluate the fixed fixtures above.
                if pred and not eval(pred,{},dict(e=e,d=d)):
                    expected.append(65535)
                    continue
                v=eval(expr,{},dict(e=e,d=d))
                values.append(v)
                expected.append(v if l<=v<=h else 65535)
            bad=sum(not l<=v<=h for v in values)
            for flow in False,True:
                lo,hi,kind=analyze(case,flow)
                assert lo<=min(values)<=max(values)<=hi
                assert kind!='safe' or bad==0
                assert kind!='reject' or bad==len(values)
            if kind!='reject':
                n=len(pairs)
                arr=ct.c_uint16*n
                x,y=map(lambda seq: arr(*seq),zip(*pairs))
                for mode in ['flow','always','partial']+(['manual'] if name in ('guard','subtract') else []):
                    fn,_=build(tmp,case,mode)
                    out=arr(*([65535]*n))
                    assert fn(x,y,out,n)==bad and list(out)==expected
            w.writerow([*case,analyze(case,False)[2],kind,lo,hi,min(values),max(values),len(values),bad])

def bench(tmp):
    rng=random.Random(713)
    n=2**20
    arr=ct.c_uint16*n
    x=arr(*(rng.randrange(8) for _ in range(n)))
    y=arr(*(rng.randrange(4) for _ in range(n)))
    out=arr()
    with open('times.csv','w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['case','round','mode','ns','text_sha256'])
        for case in cases[:2]:
            modes=['manual','always','flow','partial']
            funcs={m:build(tmp,case,m) for m in modes}
            results=set()
            for fn,_ in funcs.values():
                ct.memset(out,255,ct.sizeof(out))
                results.add((fn(x,y,out,n),bytes(out)))
            assert len(results)==1
            ratios=[]
            for r in range(31):
                rng.shuffle(modes)
                elapsed={}
                for m in modes:
                    fn,digest=funcs[m]
                    fn(x,y,out,n)
                    t=time.perf_counter_ns()
                    for _ in range(12):
                        fn(x,y,out,n)
                    elapsed[m]=time.perf_counter_ns()-t
                    w.writerow([case[0],r,m,elapsed[m],digest])
                ratios.append(elapsed['flow']/elapsed['manual'])
            print(case[0],statistics.median(ratios),len(set(d for _,d in funcs.values())))

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as path:
        verify(Path(path))
        bench(Path(path))
