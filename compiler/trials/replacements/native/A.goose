export fn apply(pack: u64, n: u64, live: bool) -> u64 {
    var p = pack;
    var i: u64 = 0;
    var mode = live;
    var sum: u64 = 0;
    while i < n {
        let d = p % 8;
        if d == 0 {
            mode = false;
        } else {
            if !mode {
                if d == 4 && sum > 0 {
                    sum = sum - 1;
                }
                mode = d >= 5;
            } else {
                if d >= 5 {
                    sum = sum + 3;
                } else {
                    sum = sum + 1;
                }
                mode = d < 6;
            }
        }
        i = i + 1;
        p = p / 8;
    }
    return sum;
}
fn main() {}
