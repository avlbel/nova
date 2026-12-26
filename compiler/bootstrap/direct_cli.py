"""Install one-hop direct copies alongside the unmodified record profile."""

import direct_examples
import direct_fields
import direct_host
import direct_patch
import profile_cli
import record_cli
import record_host

study = profile_cli.Study(record_host, direct_host, b"fn_direct_source(", direct_patch,
                          direct_fields, direct_examples, (444, 14708),
                          {"directFirst": "6:12", "directTrap": "5:13", "directWrite": "7:6"},
                          previous=record_cli.study)
module = study.module

if __name__ == "__main__":
    study.main()
