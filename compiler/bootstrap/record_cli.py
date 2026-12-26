"""Cross-check literal and copied element field targets against method_host."""

import method_cli
import method_host
import profile_cli
import record_examples
import record_fields
import record_host
import record_patch

study = profile_cli.Study(method_host, record_host, b"fn_record_locals(", record_patch,
                          record_fields, record_examples, (401, 13513),
                          {"recordIndex": "5:8", "recordTrap": "4:12", "recordDivisor": "6:9"},
                          previous=method_cli.study)
module = study.module

if __name__ == "__main__":
    study.main()
