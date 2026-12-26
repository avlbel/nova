"""Insert @ at the expected statement start before running the native variant."""

DIRECT = {
    "array": "fn f(){\n let x=1\n @var a=Array<usize>()\n}",
    "unicode": 'fn f(){\r\n let x="вход"\r\n @var a=Array<i32>()\r\n}',
    "inner": "fn f(){if true{\n @var a=Array<usize>()\n}}",
    "else": "fn f(){if true{}else{\n @var a=Array<i32>()\n}}",
    "method": "fn f(a:&mut Array<usize>){\n a.push(2)\n @a.truncate(0)\n}",
    "call": "fn f(){\n @absent(1)\n}",
    "write": "fn f(a:usize){\n @a=1\n}",
    "shape_first": "fn f(){\n absent()\n @var a=Array<i32>()\n}",
    "two_shapes": "fn f(){\n @var a=Array<i32>()\n var b=Array<i32>()\n}",
    "two_functions": "fn f(){\n @absent(1)\n}\nfn g(){var a=Array<i32>()}",
    "after_record": "struct R{n:usize}\nfn f(){let x=2\n @absent(x)}",
}
UNCHANGED = {
    "good": "fn f()->usize{return 1}\nfn g(){f()}",
    "signature": "fn f(a:&i32)->&i32{return a}",
    "precedence": "fn f(){missing()}\nfn x(a:&i32)->&i32{return a}",
    "syntax": "fn f(){missing()}\nfn g(",
    "type": "fn f()->usize{return false}",
    "unknown": "fn f()->usize{return absent}",
    "empty": "",
}
