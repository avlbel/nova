use std::cell::RefCell;
#[derive(Clone, Copy, Default)]
struct Actor { id: u32, x: u16, energy: u16, leader: u32, version: u32 }
#[derive(Clone, Copy, Default)]
struct Entry { id: u32, value: u32, prev: u32, next: u32 }
const _: () = assert!(size_of::<Actor>() == 16 && size_of::<Entry>() == 16);

thread_local! {
    static ACTORS: RefCell<Vec<Actor>> = const { RefCell::new(Vec::new()) };
    static ENTRIES: RefCell<Vec<Entry>> = const { RefCell::new(Vec::new()) };
}

#[no_mangle]
pub extern "C" fn world(n: usize, mut r: usize, w: usize) -> usize {
    ACTORS.with_borrow_mut(|p| {
        p.clear();
        p.resize(w, Actor::default());
        let mut hash = 0;
        for i in 0..n {
            r = (r*48271+1)%2147483647;
            let (a,b) = (r%w,(r>>15)%w);
            let mut e = p[a];
            let mut score = 0;
            if e.id != 0 {
                let step = if e.version != 0 && p[e.leader as usize].id == e.version {
                    p[e.leader as usize].energy%5+2
                } else {
                    e.leader = b as u32;
                    e.version = p[b].id;
                    1
                };
                e.x = (e.x+step)%4096;
                score = e.id as usize + e.x as usize + e.energy as usize*4096;
                e.energy -= 1;
                if e.energy == 0 { e.id = 0; }
            } else {
                e = Actor {id:(i+1) as u32, x:(b%4096) as u16, energy:7,
                           leader:b as u32,version:p[b].id};
            }
            p[a] = e;
            hash = (hash*65537+score)%1000000007;
        }
        hash
    })
}

#[no_mangle]
pub extern "C" fn cache(n: usize, mut r: usize, w: usize) -> usize {
    ENTRIES.with_borrow_mut(|p| {
        p.clear();
        p.resize(2*w, Entry::default());
        let nil = u32::MAX;
        let (mut head,mut tail) = (nil,nil);
        let (mut hash,mut used) = (0,0);
        for i in 0..n {
            r = (r*48271+1)%2147483647;
            let k = r%(2*w);
            let mut e = p[k];
            let mut score = 0;
            if e.id != 0 {
                score = e.value as usize + e.id as usize;
                if e.prev != nil { p[e.prev as usize].next = e.next; } else { head = e.next; }
                if e.next != nil { p[e.next as usize].prev = e.prev; } else { tail = e.prev; }
            } else {
                if used == w {
                    score = tail as usize;
                    p[score].id = 0;
                    tail = p[score].prev;
                    if tail != nil { p[tail as usize].next = nil; } else { head = nil; }
                } else { used += 1; }
                e.id = (i+1) as u32;
                e.value = ((k*97+11)%65521) as u32;
            }
            e.prev = nil;
            e.next = head;
            p[k] = e;
            if head != nil { p[head as usize].prev = k as u32; } else { tail = k as u32; }
            head = k as u32;
            hash = (hash*65537+score)%1000000007;
        }
        hash
    })
}
