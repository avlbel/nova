fn channel(code: u64) -> u64 { return code % 65; }
fn slot(x: u64) -> u64 { return x * 3; }
fn encode(code: u64) -> u64 { return slot(channel(code)) + 1; }

export fn report(events: const u64[:], weights: const u64[:]) -> u64 {
    if weights.len < 194 { return 0; }
    var ids: u64[>..] = [];
    var i: i64 = 0;
    while i < events.len {
        ids.push(encode(events[i]));
        i += 1;
    }
    var sum: u64 = 0;
    var j: i64 = 0;
    while j < ids.len {
        sum += weights[ids[j] as! i64];
        j += 1;
    }
    return sum;
}
fn main() {}
