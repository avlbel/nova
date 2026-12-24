/* The extended Nova entry points delegate to the base command first. */
#include "probe_arrays.h"
#define REF_ANALYZE(codes,...) fn_loan_flow(__VA_ARGS__)
#define REF_KEEP_CODES 0
#define REF_REPORT(text,tokens,heads,...) fn_report_loan(text,tokens,__VA_ARGS__)
#include "refs_driver.c"
