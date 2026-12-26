"""Check indexed local arrays and mutable elements against the value profile."""

import array_examples
import array_fields
import array_host
import array_patch
import profile_cli
import value_host

study = profile_cli.Study(value_host, array_host, b"fn_local_arrays(", array_patch,
                          array_fields, array_examples, (315, 11915),
                          {"localArrayFirst": "5:9", "localArrayUnused": "5:8",
                           "localArrayDivisor": "8:9"})
module = study.module

if __name__ == "__main__":
    study.main()
