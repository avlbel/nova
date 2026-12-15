struct Versioned {
    id: u32, prev_version: u32, next_version: u32,
    prev: u16, next: u16, value: u16, unused: u16
}

export fn version(n: u64, seed: u64, w: u64) -> u64 {
    var p: Versioned[>..] = [];
    let count = w * 2;
    for j in count { p.push(Versioned { .. }); }
    var head: u16 = 0;
    var tail: u16 = 0;
    var hv: u32 = 0;
    var tv: u32 = 0;
    var used: u64 = 0;
    var r = seed;
    var hash: u64 = 0;
    for i in n {
        r = (r * 48271 + 1) % 2147483647;
        let k = (r % count) as! u16;
        var score: u64 = 0;
        var e = p[k];
        if e.id != 0 {
            score = (e.value as u64) + e.id;
            if e.prev_version != 0 && p[e.prev].id == e.prev_version {
                p[e.prev].next = e.next;
                p[e.prev].next_version = e.next_version;
            } else { head = e.next; hv = e.next_version; }
            if e.next_version != 0 && p[e.next].id == e.next_version {
                p[e.next].prev = e.prev;
                p[e.next].prev_version = e.prev_version;
            } else { tail = e.prev; tv = e.prev_version; }
        } else {
            if used == w {
                assert(tv != 0 && p[tail].id == tv);
                score = tail;
                p[tail].id = 0;
                tv = p[tail].prev_version;
                tail = p[tail].prev;
                if tv != 0 && p[tail].id == tv {
                    p[tail].next = 0;
                    p[tail].next_version = 0;
                } else { head = 0; hv = 0; }
            } else { used += 1; }
            e.id = (i + 1) as! u32;
            e.value = (((k as u64) * 97 + 11) % 65521) as! u16;
        }
        e.prev = 0;
        e.prev_version = 0;
        e.next = head;
        e.next_version = hv;
        p[k] = e;
        if hv != 0 && p[head].id == hv {
            p[head].prev = k;
            p[head].prev_version = e.id;
        } else { tail = k; tv = e.id; }
        head = k;
        hv = e.id;
        hash = (hash * 65537 + score) % 1000000007;
    }
    return hash;
}

fn main() {}
