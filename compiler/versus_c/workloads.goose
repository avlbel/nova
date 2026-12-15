struct Actor { id: u32, x: u16, energy: u16, leader: u32, version: u32 }
struct Entry { id: u32, value: u32, prev: u32, next: u32 }

export fn world(n: u64, seed: u64, w: u64) -> u64 {
    var p: Actor[>..] = [];
    for j in w { p.push(Actor { .. }); }
    var r = seed;
    var hash: u64 = 0;
    for i in n {
        r = (r * 48271 + 1) % 2147483647;
        let a = r % w;
        let b = (r >> 15) % w;
        var score: u64 = 0;
        var e = p[a];
        if e.id != 0 {
            var step: u16 = 1;
            if e.version != 0 && p[e.leader].id == e.version {
                step = p[e.leader].energy % 5 + 2;
            } else {
                e.leader = b as! u32;
                e.version = p[b].id;
            }
            e.x = (e.x + step) % 4096;
            score = (e.id as u64) + e.x + (e.energy as u64) * 4096;
            e.energy -= 1;
            if e.energy == 0 { e.id = 0; }
        } else {
            e = Actor { (i + 1) as! u32, (b % 4096) as! u16, 7, b as! u32, p[b].id };
        }
        p[a] = e;
        hash = (hash * 65537 + score) % 1000000007;
    }
    return hash;
}

export fn cache(n: u64, seed: u64, w: u64) -> u64 {
    var p: Entry[>..] = [];
    let count = w * 2;
    for j in count { p.push(Entry { .. }); }
    let nil: u32 = 4294967295;
    var head = nil;
    var tail = nil;
    var used: u64 = 0;
    var r = seed;
    var hash: u64 = 0;
    for i in n {
        r = (r * 48271 + 1) % 2147483647;
        let k = (r % count) as! u32;
        var score: u64 = 0;
        var e = p[k];
        if e.id != 0 {
            score = (e.value as u64) + e.id;
            if e.prev != nil { p[e.prev].next = e.next; } else { head = e.next; }
            if e.next != nil { p[e.next].prev = e.prev; } else { tail = e.prev; }
        } else {
            if used == w {
                score = tail;
                p[tail].id = 0;
                tail = p[tail].prev;
                if tail != nil { p[tail].next = nil; } else { head = nil; }
            } else { used += 1; }
            e.id = (i + 1) as! u32;
            e.value = (((k as u64) * 97 + 11) % 65521) as! u32;
        }
        e.prev = nil;
        e.next = head;
        p[k] = e;
        if head != nil { p[head].prev = k; } else { tail = k; }
        head = k;
        hash = (hash * 65537 + score) % 1000000007;
    }
    return hash;
}

fn main() {}
