#include <algorithm>
#include <cstdint>
#include <vector>

struct Actor { uint32_t id; uint16_t x, energy; uint32_t leader, version; };
struct Entry { uint32_t id, value, prev, next; };
static_assert(sizeof(Actor)==16 && sizeof(Entry)==16);

extern "C" uint64_t world(uint64_t n, uint64_t r, uint64_t w) {
    static std::vector<Actor> p;
    p.assign(w, Actor{});
    uint64_t hash = 0;
    for (uint64_t i=0; i<n; ++i) {
        r = (r*48271+1)%2147483647;
        auto a = r%w, b = (r>>15)%w;
        auto &e = p[a];
        uint64_t score = 0;
        if (e.id) {
            unsigned step = 1;
            if (e.version && p[e.leader].id==e.version)
                step = p[e.leader].energy%5+2;
            else {
                e.leader = b;
                e.version = p[b].id;
            }
            e.x = (e.x+step)%4096;
            score = uint64_t(e.id)+e.x+e.energy*4096;
            if (!--e.energy) e.id = 0;
        } else {
            e = Actor{uint32_t(i+1), uint16_t(b%4096), 7, uint32_t(b), p[b].id};
        }
        hash = (hash*65537+score)%1000000007;
    }
    return hash;
}

extern "C" uint64_t cache(uint64_t n, uint64_t r, uint64_t w) {
    static std::vector<Entry> p;
    p.assign(2*w, Entry{});
    constexpr auto nil = UINT32_MAX;
    uint32_t head = nil, tail = nil;
    uint64_t hash = 0, used = 0;
    for (uint64_t i=0; i<n; ++i) {
        r = (r*48271+1)%2147483647;
        uint32_t k = r%(2*w);
        auto &e = p[k];
        uint64_t score = 0;
        if (e.id) {
            score = uint64_t(e.value)+e.id;
            if (e.prev!=nil) p[e.prev].next = e.next;
            else head = e.next;
            if (e.next!=nil) p[e.next].prev = e.prev;
            else tail = e.prev;
        } else {
            if (used==w) {
                score = tail;
                p[tail].id = 0;
                tail = p[tail].prev;
                if (tail!=nil) p[tail].next = nil;
                else head = nil;
            } else ++used;
            e.id = i+1;
            e.value = (uint64_t(k)*97+11)%65521;
        }
        e.prev = nil;
        e.next = head;
        if (head!=nil) p[head].prev = k;
        else tail = k;
        head = k;
        hash = (hash*65537+score)%1000000007;
    }
    return hash;
}
