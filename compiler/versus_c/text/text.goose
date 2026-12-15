struct Row { value: u8[varint] }
extern fn built(bytes: u64);
extern fn consumed();

fn digest(s: const u8[:], h: u64) -> u64 {
    var total: u64 = 0;
    for b in s { total += b; }
    return (h * 65537 + total + (s.len as u64) * 257) % 1000000007;
}

export fn work(data: const u8[:], ends: const u32[:], query: const u32[:], scan: u64) -> u64 {
    var rows: Row[>..] = [];
    var refs: (Row&)[>..] = [];
    var start: u32 = 0;
    for stop in ends {
        let row .= rows.push(Row { value: data[start..stop] });
        if query.len > 0 { refs.push(row); }
        start = stop;
    }
    built((bytes_of(rows).len as! u64) + (refs.len as u64) * 8);
    var hash: u64 = 0;
    if scan != 0 {
        for row in rows { hash = digest(row.value, hash); }
    }
    for k in query { hash = digest(refs[k].value, hash); }
    consumed();
    return hash;
}

fn main() {}
