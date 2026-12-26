"""Verify every distinct lookup in the original set and both extended modules."""

import method_cli
import profile_sites

if __name__ == "__main__":
    profile_sites.check(method_cli.study, {"read": 24, "get": 12, "get_mut": 3}, {})
