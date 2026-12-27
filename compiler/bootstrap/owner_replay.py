"""Recheck the admitted corpus after allowing one local owner."""

from admission_delta import replay


def digests(logs):
    return [line.split()[4] for line in logs if line[:1].isdigit()]


if __name__ == "__main__":
    replay("discard-replay.txt", digests, ("B4_PROFILE", "body"))
