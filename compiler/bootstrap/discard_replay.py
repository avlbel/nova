"""Recheck the admitted corpus after allowing a discarded direct call."""

from admission_delta import replay


def digests(logs):
    return [line.split()[-1] for line in logs if line.startswith("largest ")]


if __name__ == "__main__":
    replay("admitted.txt", digests, ("B4_CHECK", "type_mismatch"))
