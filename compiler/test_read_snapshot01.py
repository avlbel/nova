"""The version used to read a delta and the version that may be edited are distinct."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import TestCase
from unittest.mock import patch

from trials.readpacks import snapshot_client as client
from trials.readpacks.retry_client import RetryClient


A = ("// начало\r\n" + "    let x = 1\n" * 75 + "one").encode()
B = A.replace(b"one", b"two")
C = B.replace(b"two", b"six")
D = C.replace(b"six", b"ten")
KEY = "trial", 1


def edit(data):
    return data.replace(b"six", b"new")


class ReadSnapshot(TestCase):
    def setUp(self):
        self.document = client.Document(A)
        self.client = client.Client()
        self.args = (KEY, self.document)

    def test_from_delivered_base(self):
        self.assertEqual(self.client.card(*self.args), A)
        self.document.publish(B)
        self.document.publish(C)
        reply = self.client.update(*self.args)
        self.assertTrue(reply.startswith(client.rcs.NOTE))
        self.assertEqual(client.rcs._restore(A, reply[len(client.rcs.NOTE):], len(C)), C)
        self.assertEqual(self.client.stage(*self.args, edit), edit(C))
        self.assertTrue(self.client.commit(*self.args))
        self.assertEqual(self.document.read().data, edit(C))
        self.assertFalse(self.client.commit(*self.args))

    def test_conflict_requires_refresh_and_new_submission(self):
        self.client.card(*self.args)
        self.document.publish(C)
        self.client.update(*self.args)
        self.client.stage(*self.args, edit)
        self.document.publish(D)
        self.assertFalse(self.client.commit(*self.args))
        self.assertFalse(self.client.commit(*self.args))
        self.assertEqual(self.document.read().data, D)
        self.assertEqual(self.client.retained(), 0)
        self.client.update(*self.args)
        self.assertFalse(self.client.commit(*self.args))
        self.client.stage(*self.args, lambda text: text + b"\n")
        self.assertTrue(self.client.commit(*self.args))
        self.assertEqual(self.document.read().data, D + b"\n")

    def test_boundaries_and_retention(self):
        for start, end in ((b"", b""), (A, b""), (b"", B), (A, b"1"),
                           (A, b"k" * client.reader.MAX_BYTES),
                           (A, b"\n" * client.reader.MAX_LINES)):
            doc = client.Document(start)
            self.client.card(KEY, doc)
            doc.publish(end)
            self.assertEqual(self.client.update(KEY, doc), client.FULL + end)
        for bad in (b"\x80", b"k" * (client.reader.MAX_BYTES + 1), "text"):
            with self.assertRaises(ValueError):
                self.document.publish(bad)
            self.assertEqual(self.document.read().data, A)

    def test_eviction_wrong_task_and_wrong_document(self):
        other = client.Document(A)
        for wrong in ((("trial", 2), self.document), (KEY, other)):
            self.client.card(*self.args)
            self.assertEqual(self.client.update(*wrong), client.FULL + A)
            with self.assertRaises(ValueError):
                self.client.stage(*self.args, edit)
            self.client.update(*self.args)
            self.client.stage(*self.args, lambda data: B)
            self.assertFalse(self.client.commit(*wrong))
            self.assertFalse(self.client.commit(*self.args))
            self.assertEqual(self.document.read().data, A)
            self.assertEqual(other.read().data, A)
        self.client.card(*self.args)
        self.client.evict()
        self.document.publish(B)
        self.assertEqual(self.client.update(*self.args), client.FULL + B)
        self.client.stage(*self.args, lambda data: A)
        self.client.evict()
        self.assertFalse(self.client.commit(*self.args))
        self.assertEqual(self.document.read().data, B)

    def test_choose_by_visible_bytes(self):
        same = b"x" * (len(client.rcs.NOTE) - len(client.FULL))
        for extra in (b"", b"x"):
            text = same + extra
            expected = client.rcs.NOTE if extra else client.FULL + text
            self.assertEqual(client.render(text, text), expected)

    def test_bad_reply_does_not_authorize_a_write(self):
        self.client.card(*self.args)
        with self.assertRaises(ValueError):
            self.client.stage(*self.args, edit)
        self.document.publish(C)
        for reply in (b"d1 1\n", client.rcs._diff(C, D), b"bad\n"):
            self.client.update(*self.args, delta=False)
            self.client.stage(*self.args, edit)
            with patch.object(client.rcs, "_diff", return_value=reply), self.assertRaises(ValueError):
                self.client.update(*self.args)
            self.assertFalse(self.client.commit(*self.args))
            self.assertEqual(self.document.read().data, C)

    def test_version_not_byte_equality(self):
        self.client.update(*self.args)
        self.client.stage(*self.args, lambda data: C)
        self.document.publish(D)
        self.document.publish(A)
        self.assertFalse(self.client.commit(*self.args))
        self.assertEqual(self.document.read().data, A)

    def test_two_writers(self):
        gate = Barrier(2)

        def writer(new):
            session = client.Client()
            session.update(*self.args)
            session.stage(*self.args, lambda data: new)
            gate.wait(timeout=10)
            return session.commit(*self.args)

        with ThreadPoolExecutor(2) as pool:
            wins = list(pool.map(writer, [B, C]))
        self.assertEqual(sum(wins), 1)
        self.assertEqual(self.document.read().data, (B, C)[wins.index(True)])


class RetrySnapshot(TestCase):
    def setUp(self):
        self.document = client.Document(A)
        self.client = RetryClient()
        self.args = (KEY, self.document)

    def test_retry_uses_the_delivered_base_only(self):
        base = b"".join(f"let v{i} = {i}\n".encode() for i in range(80))
        other = base.replace(b"v30 = 30", b"v30 = 42")
        later = other.replace(b"v50 = 50", b"v50 = 53")
        self.document.publish(base)
        self.client.update(*self.args)
        draft = self.client.stage(*self.args, lambda text: b"// draft\n" + text)
        self.document.publish(other)
        self.assertFalse(self.client.commit(*self.args, keep_on_conflict=True))
        self.assertEqual(self.document.read().data, other)
        self.assertEqual(self.client.retained(), len(base))
        self.assertFalse(self.client.commit(*self.args))
        with self.assertRaises(ValueError):
            self.client.stage(*self.args, edit)
        self.document.publish(later)
        reply = self.client.update(*self.args)
        self.assertEqual(reply, client.rcs.NOTE + client.rcs._diff(base, later))
        for wrong in (draft, other):
            self.assertNotEqual(reply, client.rcs.NOTE + client.rcs._diff(wrong, later))
        self.assertFalse(self.client.commit(*self.args))
        self.client.stage(*self.args, lambda data: data + b"// new\n")
        self.assertTrue(self.client.commit(*self.args, keep_on_conflict=True))
        self.assertEqual(self.document.read().data, later + b"// new\n")
        self.assertEqual(self.client.retained(), 0)

    def test_retry_twice_and_return_to_identical_bytes(self):
        self.client.update(*self.args)
        for old, new in ((A, B), (B, C), (C, C)):
            self.client.stage(*self.args, lambda _: D)
            self.document.publish(A)
            self.document.publish(new)
            self.assertFalse(self.client.commit(*self.args, keep_on_conflict=True))
            self.assertEqual(self.client.update(*self.args), client.rcs.NOTE + client.rcs._diff(old, new))
        self.client.stage(*self.args, edit)
        self.assertTrue(self.client.commit(*self.args))
        self.assertEqual(self.document.read().data, edit(C))

    def test_retry_is_scoped_and_can_be_lost(self):
        def stale():
            self.document.publish(A)
            self.client.update(*self.args)
            self.client.stage(*self.args, lambda _: D)
            self.document.publish(C)
            self.assertFalse(self.client.commit(*self.args, keep_on_conflict=True))

        for other in ((KEY, client.Document(C)), (("trial", 2), self.document)):
            stale()
            self.assertEqual(self.client.update(*other), client.FULL + C)
        stale()
        self.client.evict()
        self.assertEqual(self.client.update(*self.args), client.FULL + C)
        stale()
        with patch.object(client.rcs, "_diff", return_value=b"bad"), self.assertRaises(ValueError):
            self.client.update(*self.args)
        self.assertEqual(self.client.retained(), 0)
        self.assertFalse(self.client.commit(*self.args))
        with self.assertRaises(ValueError):
            self.client.stage(*self.args, edit)
        self.assertEqual(self.document.read().data, C)
        self.client.update(*self.args)
        self.client.stage(*self.args, edit)
        self.assertFalse(self.client.commit(KEY, client.Document(C), keep_on_conflict=True))
        self.assertEqual(self.client.retained(), 0)

    def test_concurrent_retry_preserves_first_edit(self):
        gate = Barrier(2)
        clients = [RetryClient(), RetryClient()]

        def writer(i):
            session = clients[i]
            session.update(*self.args)
            session.stage(*self.args, lambda raw: raw + bytes([65+i]))
            gate.wait(timeout=10)
            return session.commit(*self.args, keep_on_conflict=True)

        with ThreadPoolExecutor(2) as pool:
            wins = list(pool.map(writer, [0, 1]))
        self.assertEqual(sum(wins), 1)
        win, lose = wins.index(True), wins.index(False)
        other = clients[lose]
        self.assertEqual(clients[win].retained(), 0)
        self.assertEqual(other.retained(), len(A))
        target = A + bytes([65+win])
        self.assertEqual(other.update(*self.args), client.render(A, target))
        other.stage(*self.args, lambda text: text + bytes([65+lose]))
        self.assertTrue(other.commit(*self.args, keep_on_conflict=True))
        self.assertEqual(self.document.read().data, target + bytes([65+lose]))
