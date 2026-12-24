"""Named responses from the optional --paths tool. Full checks stay independent."""

from hashlib import sha256
from pathlib import Path
import subprocess as sp

import refs_check as refs
import substitute_cases as cases
from subset import Compiler, Error


def named(answer, caller):
    return (*answer, caller) if answer[0] == "ok" else answer


def frozen():
    for text, answer in cases.frozen():
        yield text.encode(), named(answer, "f")
