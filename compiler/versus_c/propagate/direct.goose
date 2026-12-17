export fn report(events: const u64[:], weights: const u64[:]) -> u64 {
    if weights.len < 194 { return 0; }
    var i: i64 = 0;
    var sum: u64 = 0;
    while i < events.len {
        sum += weights[encode(events[i]) as! i64];
        i += 1;
    }
    return sum;
}
fn main() {}
