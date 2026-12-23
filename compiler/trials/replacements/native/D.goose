export fn apply(pack: u64, n: u64, live: bool) -> u64 {
    var p = pack;
    var i: u64 = 0;
    var mode = live;
    var sum: u64 = 0;
    var x: u64 = 0;
    while i < n {
        let d = p % 8;
        if d == 0 {
            x = 0;
        } else {
            if d == 7 {
                mode = !mode;
            } else {
                if d == 6 {
                    if mode && x > 0 {
                        sum = sum + x;
                        mode = false;
                    } else {
                        sum = 0;
                    }
                    x = 0;
                } else {
                    if x == 0 || (mode && x > d) {
                        x = d;
                    } else {
                        if mode {
                            sum = sum + d + x;
                        } else {
                            sum = sum + d;
                        }
                        x = 0;
                    }
                }
            }
        }
        i = i + 1;
        p = p / 8;
    }
    if !mode {
        sum = sum + x;
    }
    return sum;
}
fn main() {}
