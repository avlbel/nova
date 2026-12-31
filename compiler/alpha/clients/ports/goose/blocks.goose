// Select one of S, U, N, W and R before compiling. No dispatch inside a loop.
const TASK = 1;

fn decimal(n: u64, dst: u8[:], at: i64) -> i64 {
    var place: u64 = 1;
    while place <= n / 10 { place *= 10; }
    var j = at;
    while place > 0 {
        dst[j] = (48 + n / place % 10) as u8;
        j += 1;
        place /= 10;
    }
    return j;
}

export fn process_bytes(s: u64[:], src: const u8[:], dst: u8[:]) -> i64 {
    var i: i64 = 0;
    var j: i64 = 0;
    if TASK == 1 {
        var inside = s[0] != 0;
        while i < src.len {
            let b = src[i];
            let space = b == 9 || b == 32;
            if !space || !inside {
                dst[j] = if space { 32 } else { b };
                j += 1;
            }
            inside = space;
            i += 1;
        }
        s[0] = if inside { 1 } else { 0 };
    } else if TASK == 2 {
        var pending = s[0] != 0;
        while i < src.len {
            let b = src[i];
            if pending {
                if b == 110 { dst[j] = 10; }
                else if b == 116 { dst[j] = 9; }
                else {
                    if b != 92 {
                        dst[j] = 92;
                        j += 1;
                    }
                    dst[j] = b;
                }
                pending = false;
                j += 1;
            } else if b == 92 {
                pending = true;
            } else {
                dst[j] = b;
                j += 1;
            }
            i += 1;
        }
        if src.len == 0 && pending {
            dst[0] = 92;
            return 1;
        }
        s[0] = if pending { 1 } else { 0 };
    } else if TASK == 3 {
        if src.len == 0 {
            j = decimal(s[1], dst, 0);
            dst[j] = 10;
            return j + 1;
        }
        // Zero marks the start of the stream, octets are encoded as 1..256.
        var previous = s[0];
        var total = s[1];
        while i < src.len {
            let current = (src[i] as u64) + 1;
            if previous == current { total += 1; }
            previous = current;
            i += 1;
        }
        s[0] = previous;
        s[1] = total;
    } else if TASK == 4 {
        if src.len == 0 {
            j = decimal(s[0], dst, 0);
            dst[j] = 32;
            j = decimal(s[1], dst, j + 1);
            dst[j] = 32;
            j = decimal(s[2], dst, j + 1);
            dst[j] = 10;
            return j + 1;
        }
        var lines = s[0];
        var words = s[1];
        var inside = s[3] != 0;
        while i < src.len {
            let b = src[i];
            if b == 10 { lines += 1; }
            let space = b == 32 || (b >= 9 && b <= 13);
            if !inside && !space { words += 1; }
            inside = !space;
            i += 1;
        }
        s[0] = lines;
        s[1] = words;
        s[2] += src.len as u64;
        s[3] = if inside { 1 } else { 0 };
    } else {
        var pending = s[0] != 0;
        while i < src.len {
            let b = src[i];
            if pending && b != 10 {
                dst[j] = 13;
                j += 1;
            }
            pending = b == 13;
            if !pending {
                dst[j] = b;
                j += 1;
            }
            i += 1;
        }
        if src.len == 0 && pending {
            dst[0] = 13;
            return 1;
        }
        s[0] = if pending { 1 } else { 0 };
    }
    return j;
}

fn main() {}
