export fn fn_work(x: u64) u64 {
    if (x % 113 == 17) return x % 31 + 9;
    return x % 31 + 1;
}
