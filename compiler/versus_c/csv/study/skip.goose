extern fn publish(bytes: const u8[:], cuts: const u32[:], rows: const u64[:]);

export fn parse(input: const u8[:]) -> u64 {
    var bytes: u8[>..] = [];
    var cuts: u32[>..] = [];
    var rows: u64[>..] = [];
    cuts.push(0);
    var i: i64 = 0;
    let n = input.len;
    while i < n {
        if input[i] != 10 && input[i] != 13 {
            while true {
                if i < n && input[i] == 34 {
                    i += 1;
                    while true {
                        if i == n { return 0; }
                        if input[i] != 34 {
                            let start = i;
                            i += 1;
                            while i < n && input[i] != 34 { i += 1; }
                            if i == n { return 0; }
                            bytes.append(input[start..i]);
                        }
                        i += 1;
                        if i == n || input[i] != 34 { break; }
                        bytes.push(34);
                        i += 1;
                    }
                } else {
                    let start = i;
                    while i < n && input[i] != 44 && input[i] != 10 && input[i] != 13 {
                        if input[i] == 34 { return 0; }
                        i += 1;
                    }
                    bytes.append(input[start..i]);
                }
                cuts.push(bytes.len as! u32);
                if i == n || input[i] != 44 { break; }
                i += 1;
            }
        }
        rows.push((cuts.len - 1) as! u64);
        if i < n {
            let b = input[i];
            if b != 10 && b != 13 { return 0; }
            i += 1;
            if b == 13 && i < n && input[i] == 10 { i += 1; }
        }
    }
    publish(bytes, cuts, rows);
    return 1;
}

fn main() {}
