export fn fn_work(x: u64) u64 {
    const price = x % 65536;
    const units = x / 65536 % 512;
    const discount = x / 33554432 % 512;
    const subtotal = price * units;
    if (subtotal <= discount) return 0;
    const due = subtotal - discount;
    return due + (due * 7 + 50) / 100;
}
