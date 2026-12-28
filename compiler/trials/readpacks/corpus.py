"""Reconstruct the read requests without applying filters or checking anything out."""
from collections import defaultdict
from pathlib import PurePosixPath

from history import BASE, TIP, blob, history, _git
from present import HERE, drafts, edit, read_log, seats


def tree(revision):
    result = {}
    for entry in _git("ls-tree", "-r", "-z", "--full-tree", revision).split(b"\0"):
        if not entry:
            continue
        meta, name = entry.split(b"\t", 1)
        mode, kind, oid = meta.split()
        if mode in (b"100644", b"100755") and name.endswith(b".nova"):
            assert kind == b"blob"
            result[name.decode()] = oid.decode()
    return result


def files(entries):
    return [(path, blob(oid)) for path, oid in entries]


def sessions():
    for seat, setup in seats().items():
        by_task = defaultdict(list)
        for row in read_log(HERE/"sessions"/(seat+".jsonl")):
            task, args = row["task"], row["args"]
            log = by_task[task]
            if args[0] == "read":
                assert edit.phase(log, args) == "read"
                order = setup["keys"][task]
                texts = drafts.complete(task, edit.snapshot(task, order, log))
                group = [(k, texts[order[edit.NAMES.index(k)]].encode()) for k in args[1:]]
                yield task, seat, "", group
            log.append(row)


def batches(entries):
    for i in range(0, len(entries), 8):
        yield files(entries[i:i+8])


def requests():
    yield from sessions()
    folders = defaultdict(list)
    tip = tree(TIP)
    for path in sorted(tip):
        if path.startswith("compiler/"):
            folders[str(PurePosixPath(path).parent)].append((path, tip[path]))
    assert sum(map(len, folders.values())) == 143
    for folder in sorted(folders):
        for batch in batches(folders[folder]):
            yield "directory", folder, TIP, batch

    current = tree(BASE)
    for commit, parent, changes in history():
        before, after = [], []
        for path, old, new in changes:
            assert current.pop(path, None) == old
            if old:
                before.append((path, old))
            if new:
                after.append((path, new))
                current[path] = new
            if old and new:
                versions = [("old/"+path, old), ("new/"+path, new)]
                yield "versions", commit, parent, files(versions)
        for label, items in (("before", before), ("after", after)):
            for batch in batches(items):
                yield label, commit, parent, batch
    assert current == tip
