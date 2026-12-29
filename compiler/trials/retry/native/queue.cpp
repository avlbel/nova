#include <cstddef>
#include <cstdint>
#include <utility>
#include <vector>

using std::size_t;

namespace {
// The contract bounds keys (including the sentinel) by 4096 and ids by 5,000,000.
using Key = std::uint32_t;
using Id = std::uint32_t;

struct Handle {
    Key key;
    Id id;
};

struct Job {
    Id id;
    Handle parent;
    Key prev, next;
};

class Queue {
    std::vector<Job> jobs;
    std::vector<Handle> bookmarks;
    const Key end;

    bool live(Handle h) const {
        return h.id && jobs[h.key].id == h.id;
    }

    void unlink(Key key) {
        const auto &job = jobs[key];
        jobs[job.prev].next = job.next;
        jobs[job.next].prev = job.prev;
    }

    void insert_before(Key key, Key right) {
        const Key left = jobs[right].prev;
        jobs[key].prev = left;
        jobs[key].next = right;
        jobs[left].next = jobs[right].prev = key;
    }

    Id erase(Key key) {
        if (!jobs[key].id) return 0;
        unlink(key);
        return std::exchange(jobs[key].id, 0);
    }

public:
    explicit Queue(Key width) : jobs(width + 1), bookmarks(width), end(width) {
        jobs[end].next = jobs[end].prev = end;
    }

    Id step(unsigned op, Key a, Key b, Id id) {
        switch (op) {
        case 0:
            if (jobs[a].id) return 0;
            jobs[a] = {id, {}, {}, {}};
            insert_before(a, end);
            return id;
        case 1:
            erase(a);
            jobs[a] = {id, {b, jobs[b].id}, {}, {}};
            // id is the one-based event number.
            insert_before(a, id % 2 ? jobs[end].next : end);
            return id;
        case 2:
            return erase(a);
        case 3:
            for (Key k = jobs[end].next; k != end; k = jobs[k].next) {
                if (!live(jobs[k].parent)) return erase(k);
            }
            return 0;
        case 4:
            bookmarks[b] = {a, jobs[a].id};
            return jobs[a].id;
        case 5: {
            const auto h = std::exchange(bookmarks[b], Handle{});
            return live(h) ? erase(h.key) : 0;
        }
        case 6: {
            static_assert(SELECTOR >= 0 && SELECTOR <= 3);
            Key k = a;
            if constexpr (SELECTOR == 1) k = b;
            if constexpr (SELECTOR == 2) k = (a + b) % end;
            if constexpr (SELECTOR == 3) k = (a + 1) % end;
            if (!jobs[k].id || live(jobs[k].parent)) return 0;
            unlink(k);
            insert_before(k, end);
            return jobs[k].id;
        }
        case 7: {
            const auto h = bookmarks[b];
            return live(h) && !live(jobs[h.key].parent) ? h.id : 0;
        }
        }
        return 0;
    }
};
} // namespace

size_t run(size_t n, size_t seed, size_t width) {
    const auto count = static_cast<Key>(width);
    Queue q(count);
    size_t hash = 0;
    for (size_t i = 0; i < n; ++i) {
        seed = (seed * 48271 + 1) % 2147483647;
        const auto r = static_cast<std::uint32_t>(seed);
        const auto result = q.step(r % 8, r / 8 % count, r / 65536 % count,
                                   static_cast<Id>(i + 1));
        hash = (hash * MULT + result) % 1000000007;
    }
    return hash;
}
