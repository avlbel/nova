export fn apply(pack: u64, n: u64, live: bool) -> u64 {
    var p = pack;
    var i: u64 = 0;
    var mode = live;
    var sum: u64 = 0;
    var x: u64 = 0;
    while i < n {
        let d = p % 8;
        if !mode {
            mode = d == 1;
        } else {
            if d != 7 && d != 0 {
                x = x + 1;
            } else {
                if d == 7 {
                    mode = x != 0;
                    if x >= 2 {
                        sum = sum + 2;
                    }
                }
                sum = sum + x;
                x = 0;
            }
        }
        i = i + 1;
        p = p / 8;
    }
    sum = sum + x;
    return sum;
}
fn main() {}
