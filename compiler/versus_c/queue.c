#include "common.h"
typedef struct { HEADER; Ticket dep; Link prev, next; } Row;
#include "links.h"

size_t fn_run(size_t n, size_t r, size_t w) {
    bounds(n, r, w);
    Row *p = reset(&rows, w, sizeof(Row));
    Ticket *saved = reset(&marks, w, sizeof(Ticket));
    Link head = NIL, tail = NIL;
    size_t hash = 0;
    for (size_t i = 0; i < n; ++i) {
        r = advance(r);
        unsigned op = r % 8;
        uint32_t a = (r >> 3) % w, b = (r >> 16) % w;
        size_t result = 0;
        if (op == 3) {
            Link h = head;
            while (present(p, w, h) && valid(p, w, p[SUB(h)].dep))
                h = p[SUB(h)].next;
            a = present(p, w, h) ? SUB(h) : UINT32_MAX;
        } else if (op == 4) {
            saved[b] = ticket(p, a);
        } else if (op == 5 || op == 7) {
            a = valid(p, w, saved[b]) ? saved[b].key : UINT32_MAX;
            if (op == 5) saved[b] = (Ticket){0};
        }
        if (a != UINT32_MAX && p[a].id && op) {
            Row *job = p + a;
            result = job->id;
            if (op == 1 || op == 2 || op == 3 || op == 5) {
                if (present(p, w, job->prev)) p[SUB(job->prev)].next = job->next;
                else head = job->next;
                if (present(p, w, job->next)) p[SUB(job->next)].prev = job->prev;
                else tail = job->prev;
                job->id = 0;
            }
        }
        if (op == 1 || (op == 0 && !p[a].id)) {
            Row *job = p + a;
            job->dep = op == 1 ? ticket(p, b) : (Ticket){0};
            result = i + 1;
            BIRTH(*job, result);
            Link h = link_to(p, a);
            if (op == 1 && i % 2 == 0) {
                job->prev = NIL;
                job->next = head;
                if (present(p, w, head)) p[SUB(head)].prev = h;
                else tail = h;
                head = h;
            } else {
                job->next = NIL;
                job->prev = tail;
                if (present(p, w, tail)) p[SUB(tail)].next = h;
                else head = h;
                tail = h;
            }
        }
        hash = mix(hash, result);
    }
    return hash;
}
