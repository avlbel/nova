"""Small independent specifications for the three event workloads."""


def peak(n, seed):
    width = 1 + seed % 64
    xs = [(i * 73 + seed) % 997 for i in range(n)]
    return max((sum(xs[j-width:j]) for j in range(width, n+1)), default=0)


def dedup(n, seed):
    seen = {}
    total = 0
    for i in range(n):
        key = (i * 37 + i // 7 + seed) % 257
        if key not in seen or i - seen[key] >= 100 + seed % 300:
            seen[key] = i
            total += (i + 1) * (key + 1)
    return total


def tickets(n, seed):
    # Old tickets refer to immutable job identities, never to replacements.
    live = {i: (i * 13 + seed) % 1009 for i in range(n)}
    for j in range(0, n, 2 + seed % 7):
        del live[j]
        live[n+j] = seed + j
    return sum((i + 1) * live.get(i, 0) for i in range(n))
