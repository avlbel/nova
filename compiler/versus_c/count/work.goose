export fn report(events: const u64[:]) -> u64 {
    var high: u64 = 0;
    var count: u64 = 0;
    var hash: u64 = 0;
    var i: i64 = 0;
    while i < events.len {
        let k = events[i] % 251;
        if k > high { high = k; }
        if k >= 100 { count += 1; }
        hash = (hash * 31 + k) % 1000003;
        i += 1;
    }
    return high + count + hash;
}
fn main() {}
