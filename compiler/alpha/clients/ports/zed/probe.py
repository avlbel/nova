"""Public Zed 0.9.0 C library boundary on Linux x86-64. No timing."""
import os
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

RAW = 'E_FFI_UNREPRESENTABLE_TYPE'
DYNAMIC = 'dynamic `[T]` array requires constant length'
FIXED = 'unsupported C-library bridge parameter `xs`'
INDEX = 'E_INVALID_OPERATOR'
MISSING = 'type `Bytes` is not a valid C ABI type'


def cases():
    # Report first failing phase. Failure must also persist in later phases.
    for scalar in ('u8', 'u64'):
        yield f'[{scalar}]', False, 'u64', '0', 0, RAW
        yield f'[{scalar}]', True, 'u64', '0', 1, DYNAMIC
        yield f'[{scalar}; 4096]', False, 'u64', '0', 2, FIXED
        yield f'[{scalar}; 4096]', True, 'u64', '0', 2, FIXED
        ptr = f'Ptr({scalar})'
        yield ptr, False, scalar, 'xs[0] else #outOfBounds -> 0', 0, INDEX
        yield ptr, False, ptr, 'xs', 3, ''
    yield 'Bytes', False, 'u64', '0', 0, RAW
    yield 'Bytes', True, 'u64', '0', 1, MISSING
    yield 'Utf8String', True, 'u64', '0', 3, ''


def verify_input(root, env, arg):
    if arg == 'Utf8String':
        body = r"""
    const char valid[] = {'A',0,'B',0};
    const char invalid[] = {(char)0xff,0};
    struct probe_probe_result a = probe_probe((struct probe_str){.ptr=valid,.len=3});
    struct probe_probe_result b = probe_probe((struct probe_str){.ptr=invalid,.len=1});
    if (a.tag != probe_probe_result_ok || b.tag != probe_probe_result_invalidArgument)
        return 2;
    if (b.invalid_param_index != 1) return 3;
"""
    else:
        body = """
    TYPE data[] = {7, 255};
    struct probe_probe_result r = probe_probe(data);
    if (r.tag != probe_probe_result_ok || r.value != data) return 4;
""".replace('TYPE', 'uint8_t' if arg == 'Ptr(u8)' else 'uint64_t')
    code = '#include "probe.h"\nint main(void) {\n' + body + '    return 0;\n}\n'
    (root / 'use.c').write_text(code)
    sp.run(['cc', '-std=c11', '-O2', 'use.c', 'libprobe.a', '-lm', '-ldl',
            '-pthread', '-o', 'use'], cwd=root, env=env, check=True, timeout=60)
    sp.run(['./use'], cwd=root, env=env, check=True, timeout=10)


def check(arg, arena, result, expr, fail_at, diagnostic):
    flag = ', arena: true' if arena else ''
    source = f'@export("c"{flag})\nprobe(xs: {arg}) -> {result} = {expr};\n'
    with TemporaryDirectory() as work:
        root = Path(work)
        env = dict(os.environ, HOME=work, TMPDIR=work)
        (root / 'probe.zed').write_text(source)
        outcomes = []
        for i, args in enumerate((
            ['check', 'probe.zed'],
            ['abi', 'dump', '--header', 'probe.zed'],
            ['build', '--c-library', '--opt', 'release', 'probe.zed', '-o', 'libprobe.a'],
        )):
            p = sp.run(['zedc', *args], cwd=root, capture_output=True, timeout=90,
                       env=env, text=True)
            assert p.returncode == int(i >= fail_at), (source, args, p)
            if p.returncode:
                assert diagnostic in p.stderr, (source, args, p)
            elif i == 1:
                assert 'probe_probe(' in p.stdout, p.stdout
            outcomes.append(p.returncode)
        assert (root / 'libprobe.a').is_file() == (fail_at == 3)
        if fail_at == 3:
            verify_input(root, env, arg)
        label = 'arena' if arena else 'raw'
        print(label, arg, expr, *outcomes, diagnostic or 'C caller ok', sep='\t')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('enable assertions')
    version = sp.check_output(['zedc', '--version'], text=True).strip()
    assert version == 'zedc 0.9.0', version
    print(version)
    for row in cases():
        check(*row)
