"""Cross-check receiver types for Pool and Store methods."""

import array_cli
import array_host
import method_examples
import method_fields
import method_host
import method_patch
import profile_cli

study = profile_cli.Study(array_host, method_host, b"fn_method_locals(", method_patch,
                          method_fields, method_examples, (360, 12800),
                          {"methodStale": "9:8", "methodForeign": "9:8",
                           "methodDeleted": "9:8", "methodArgument": "8:14"},
                          previous=array_cli.study)
module = study.module

if __name__ == "__main__":
    study.main()
