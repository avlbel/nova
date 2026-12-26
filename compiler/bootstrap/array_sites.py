"""Count local array and mutable element uses, independently of CLI testing."""

import array_cli
import profile_sites

if __name__ == "__main__":
    profile_sites.check(array_cli.study, {"index": 56, "let": 13, "var": 1},
                        {("entity", "let/call"): 24, ("struct", "let/call"): 15})
