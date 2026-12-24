/* The extended Nova entry points delegate to the base command first. */
#include "probe_arrays.h"
#define REF_ANALYZE fn_loan_flow
#define REF_REPORT(text,tokens,heads,...) fn_report_loan(text,tokens,__VA_ARGS__)
#include "refs_driver.c"
