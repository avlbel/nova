"""Independent data models. A leader is an object identity, never just a key."""
from collections import OrderedDict


def model(kind, n, seed, width):
    parent = [(i - 1) // 2 for i in range(width)]
    actors = {}
    lru = OrderedDict()
    h = 0
    r = seed
    for i in range(n):
        r = (r * 48271 + 1) % 2147483647
        a = r % width
        if kind == "tree":
            if a and (r >> 16) % 4 == 0:
                parent[a] = (r // width) % a
            while a >= 0:
                h = (h * 65537 + a + 1) % 1000000007
                a = parent[a]
            continue
        score = 0
        if kind == "world":
            b = (r >> 15) % width
            if a not in actors:
                actors[a] = [i + 1, actors.get(b), b % 4096, 7]
            else:
                actor = actors[a]
                leader = actor[1]
                if leader and leader[3]:
                    step = leader[3] % 5 + 2
                else:
                    step = 1
                    actor[1] = actors.get(b)
                actor[2] = (actor[2] + step) % 4096
                score = actor[0] + actor[2] + actor[3] * 4096
                actor[3] -= 1
                if not actor[3]:
                    del actors[a]
        elif kind == "cache":
            a = r % (2 * width)
            if a in lru:
                score = lru[a]
                lru.move_to_end(a)
            else:
                if len(lru) == width:
                    score, _ = lru.popitem(last=False)
                lru[a] = (a * 97 + 11) % 65521 + i + 1
        else:
            raise ValueError(kind)
        h = (h * 65537 + score) % 1000000007
    return h
