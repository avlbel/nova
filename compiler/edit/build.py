from pathlib import Path
import subprocess as sp
import sys

def build(src, target, cases):
    lang = src.suffix
    c = lang == '.c'
    rust = lang == '.rs'
    original = src.read_text() + '\n'
    text = ''
    for k, (initial, ops) in enumerate(cases):
        if c:
            text += f'size_t probe{k}(size_t m) {{ Wallet v = start({initial});\n'
        else:
            pub = '#[no_mangle] pub extern "C" ' if rust else ''
            text += f'{pub}fn probe{k}(m: usize) -> usize {{\n'
            text += ('let mut' if rust else 'var') + f' v = start({initial})\n'
        for op, amt in ops:
            text += f'v = apply_event(v, {op}, {amt})\n'
        text += 'return report(v, m)\n}\n'
    if c or rust:
        text = text.replace(')\n', ');\n')
    path = target.with_suffix(lang)
    path.write_text(original+text)
    if rust:
        sp.run(['rustc','--edition=2021','-Awarnings','--crate-type=cdylib',path,'-o',target],check=True)
    else:
        if not c:
            generated = target.with_suffix('.c')
            sp.run([sys.executable,str(Path(__file__).resolve().parents[1]/'nova01.py'),'--library','--emit-c',path,'-o',generated],check=True)
            path = generated
        sp.run(['cc','-shared','-Wl,-Bsymbolic','-fPIC','-std=c11',path,'-o',target],check=True)

def read(lib, k, nova):
    import ctypes
    f = getattr(lib, ('fn_' if nova else '')+'probe'+str(k))
    f.restype = ctypes.c_size_t
    return [f(i) for i in range(25)]
