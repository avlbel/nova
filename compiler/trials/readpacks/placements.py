"""Repeat the #355 source-order audit with the present sessions and binary hashes."""
from unittest.mock import patch

import grade
import decisions


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    with patch.object(grade.assess, "ROOT", grade.HERE), \
         patch.object(grade.assess, "assignments", grade.assignments), \
         patch.object(decisions, "ROOT", grade.HERE):
        decisions.check()
        decisions.binaries()
