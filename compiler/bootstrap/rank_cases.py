"""An independent oracle for at most eight statements. No continuation graph."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

STEP, FORK, RETURN = 2, 5, 6
SIZES = (1, 3, 15, 102, 807, 6951, 63240, 597864, 5815167)


def trees(n):
    # Unique decomposition into first action and suffix, or into the three
    # subtrees of a fork. Keep no catalogue of millions of trees in memory.
    if not n:
        yield ()
        return
    for rest in trees(n - 1):
        yield (STEP, *rest)
        yield (RETURN, *rest)
    for left in range(n):
        for right in range(n - left):
            for yes in trees(left):
                for no in trees(right):
                    for rest in trees(n - 1 - left - right):
                        yield ((yes, no), *rest)


def encode(tree):
    rows = []

    def number(seq):
        tagged = []
        for op in seq:
            i = len(rows)
            if isinstance(op, tuple):
                row = [FORK, 0, 0, 0, 0]
                rows.append(row)
                yes = number(op[0])
                row[1] = len(rows)
                no = number(op[1])
                row[2] = len(rows)
                tagged.append((i, yes, no))
            else:
                rows.append([op, i + 1, i + 1, 0, 0])
                tagged.append((i, None, None))
        return tagged

    def flipped(seq, rank):
        for i, yes, no in seq:
            rows[i][3] = rank
            rank += 1
            if yes is not None:
                rank = flipped(no, rank)
                rank = flipped(yes, rank)
        return rank

    def execute(seq, current):
        # A mask is a concrete path prefix. Record all its strict pairs when
        # the path returns, or at the end of the function.
        for i, yes, no in seq:
            current = [mask | (1 << i) for mask in current]
            if yes is not None:
                current = execute(yes, current) + execute(no, current)
            elif rows[i][0] == RETURN:
                finished.extend(current)
                return []
        return current

    tagged = number(tree)
    n = len(rows)
    assert flipped(tagged, 0) == n
    finished = []
    finished.extend(execute(tagged, [0]))
    for mask in finished:
        while mask:
            bit = mask & -mask
            i = bit.bit_length() - 1
            # The diagonal bit records whether i itself is ever visited.
            rows[i][4] |= mask
            mask ^= bit
    data = bytearray([n])
    for row in rows:
        data.extend(row)
    return data


def write(out, through):
    digest = sha256()
    for n in range(through + 1):
        count = 0
        for tree in trees(n):
            data = encode(tree)
            assert data[0] == n and len(data) == 1 + 5 * n
            out.write(data)
            digest.update(data)
            count += 1
        assert count == SIZES[n]
        print(n, count, out.tell(), digest.hexdigest(), flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("dest", type=Path)
    opt.add_argument("--through", type=int, choices=range(9), default=8)
    args = opt.parse_args()
    with args.dest.open("xb") as out:
        write(out, args.through)
