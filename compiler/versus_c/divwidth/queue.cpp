#include <cstdint>
#include <vector>

struct Ticket { uint32_t key, id; };
struct Job { uint32_t id; Ticket dep; uint32_t prev, next; };
static_assert(sizeof(Job) == 20 && sizeof(Ticket) == 8);

extern "C" uint64_t queue(uint64_t n, uint64_t r, uint64_t w) {
    static std::vector<Job> jobs;
    static std::vector<Ticket> marks;
    jobs.assign(w, Job{});
    marks.assign(w, Ticket{});
    constexpr auto nil = UINT32_MAX;
    uint32_t head = nil, tail = nil;
    uint64_t hash = 0;
    auto valid = [](Ticket t) { return t.id && jobs[t.key].id == t.id; };
    for (uint64_t i = 0; i < n; ++i) {
        r = (r * 48271 + 1) % 2147483647;
        unsigned op = r % 8;
        uint32_t a = (r >> 3) % w, b = (r >> 16) % w;
        uint64_t result = 0;
        if (op == 3) {
            a = head;
            while (a != nil && valid(jobs[a].dep)) a = jobs[a].next;
        } else if (op == 4) {
            marks[b] = Ticket{a, jobs[a].id};
        } else if (op == 5 || op == 7) {
            a = valid(marks[b]) ? marks[b].key : nil;
            if (op == 5) marks[b] = Ticket{};
        }
        if (a != nil && jobs[a].id && op) {
            auto &job = jobs[a];
            result = job.id;
            if (op == 1 || op == 2 || op == 3 || op == 5) {
                if (job.prev != nil) jobs[job.prev].next = job.next;
                else head = job.next;
                if (job.next != nil) jobs[job.next].prev = job.prev;
                else tail = job.prev;
                job.id = 0;
            }
        }
        if (op == 1 || (op == 0 && !jobs[a].id)) {
            // Snapshot after removal, including when a == b.
            Ticket dep = op == 1 ? Ticket{b, jobs[b].id} : Ticket{};
            result = i + 1;
            if (op == 1 && i % 2 == 0) {
                jobs[a] = Job{uint32_t(result), dep, nil, head};
                if (head != nil) jobs[head].prev = a;
                else tail = a;
                head = a;
            } else {
                jobs[a] = Job{uint32_t(result), dep, tail, nil};
                if (tail != nil) jobs[tail].next = a;
                else head = a;
                tail = a;
            }
        }
        hash = (hash * 65537 + result) % 1000000007;
    }
    return hash;
}
