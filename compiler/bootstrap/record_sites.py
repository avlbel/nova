"""Require complete coverage on prior texts and on the extended parser."""

import record_cli
import profile_sites

if __name__ == "__main__":
    profile_sites.check(record_cli.study, {}, {})
