export fn apply(pack: u64, n: u64, live: bool) -> u64 {
    var p = pack;
    var i: u64 = 0;
    var mode = live;
    var sum: u64 = 0;
    var x: u64 = 0;
    while i < n {
        let d = p % 8;
        if d == 0 || d == 7 {
            mode = d == 7;
            x = 0;
        } else {
            if mode && d == 3 && x > 0 {
                sum = sum - x;
                x = 0;
            } else {
                if !mode || d != 6 {
                    if !mode {
                        x = d;
                    } else {
                        if d > 2 {
                            x = d - 2;
                        } else {
                            x = 1;
                        }
                    }
                    sum = sum + x;
                }
            }
        }
        i = i + 1;
        p = p / 8;
    }
    return sum;
}
fn main() {}
