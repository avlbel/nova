fn fee(x: u64) -> u64 {
    if x % 113 == 17 { return x % 31 + 9; }
    return x % 31 + 1;
}
export fn report(events: const u64[:]) -> u64 {
    var total: u64 = 0;
    var i: i64 = 0;
    while i < events.len {
        let x = events[i];
        let v = fee(x);
        total += v + v;
        i += 1;
    }
    return total;
}
fn main() {}
