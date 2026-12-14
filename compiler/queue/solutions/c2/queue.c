#include <stdlib.h>

typedef struct {
    size_t key, id;
} Handle;

typedef struct Job {
    size_t id;
    Handle dependency;
    struct Job *prev, *next;
} Job;

static size_t lookup(const Job *jobs, Handle h) {
    return jobs[h.key].id == h.id ? h.id : 0;
}

static size_t erase(Job *job) {
    size_t id = job->id;
    if (id) {
        job->prev->next = job->next;
        job->next->prev = job->prev;
        job->id = 0;
    }
    return id;
}

static void insert_after(Job *prev, Job *job, size_t id, Handle dependency) {
    *job = (Job){id, dependency, prev, prev->next};
    job->next->prev = job;
    prev->next = job;
}

size_t run(size_t n, size_t seed, size_t width) {
    Job *jobs = calloc(width, sizeof *jobs);
    Handle *marks = calloc(width, sizeof *marks);
    if (!jobs || !marks) abort();
    Job q = {.prev = &q, .next = &q};
    size_t hash = 0, r = seed;
    for (size_t i = 0; i < n; ++i) {
        r = (r * 48271 + 1) % 2147483647;
        size_t op = r % 8;
        size_t a = r / 8 % width;
        size_t b = r / 65536 % width;
        size_t result = 0;
        if (op == 0 && !jobs[a].id) {
            result = i + 1;
            insert_after(q.prev, &jobs[a], result, (Handle){0, 0});
        }
        if (op == 1) {
            erase(&jobs[a]);
            result = i + 1;
            insert_after(i % 2 ? q.prev : &q, &jobs[a], result,
                         (Handle){b, jobs[b].id});
        }
        if (op == 2)
            result = erase(&jobs[a]);
        if (op == 3) {
            Job *job = q.next;
            while (job != &q && lookup(jobs, job->dependency))
                job = job->next;
            if (job != &q) result = erase(job);
        }
        if (op == 4) {
            result = jobs[a].id;
            marks[b] = (Handle){a, result};
        }
        if (op == 5) {
            if (lookup(jobs, marks[b]))
                result = erase(&jobs[marks[b].key]);
            marks[b] = (Handle){0, 0};
        }
        if (op == 6)
            result = jobs[a].id;
        if (op == 7)
            result = lookup(jobs, marks[b]);
        hash = (hash * 65537 + result) % 1000000007;
    }
    free(marks);
    free(jobs);
    return hash;
}
