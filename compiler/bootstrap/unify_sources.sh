# Private owner/counter builds only. Run after collecting the normal sources.
unify_sources() {
    local work=$1
    cat native_check.nova >> "$work/generator.nova"
    # Retain the emitter's CLI, input checks, output and JSON. Insert the exact
    # workspace, Nova call and releases from the single-module check driver.
    # Abort on drift of either splice. No user source or installed kit is edited.
    awk '
        FNR == NR {
            if (/^    ARRAY\(tokens,/) { collect = 1; alloc++ }
            if (/^    int status = fn_profile_accept\(/) { collect = 0; finish++ }
            if (/^    RELEASE\(info\)/) { collect = 2; release++ }
            if (/^    return status;/) { collect = 0; returned++ }
            if (collect == 1) init = init $0 "\n"
            if (collect == 2) close_arrays = close_arrays $0 "\n"
            next
        }
        /^    ARRAY\(tokens,/ { skip = 1; start++ }
        /^    if \(!s.f_status && fn_emit_module\(/ {
            skip = 0
            generate++
            # n in the emitter counts source bytes. Inside this block the
            # checker uses n for token count. The output scratch needs bytes.
            print "    {"
            printf "%s", init
            print "    S_Step s = step;"
            print "    ARRAY(scratch, usize, size_t, text.len);"
            print "    ARRAY(out, usize, size_t, capacity);"
            sub(/!s.f_status/, "fn_profile_accept(s, \\&heads, \\&answers)")
        }
        /&scratch,n,&out,capacity,/ {
            sub(/&scratch,n,&out,capacity,/, "\\&scratch,text.len,\\&out,capacity,")
            room++
        }
        /^    RELEASE\(answers\)/ { skip = 1; cleanup++ }
        /^    RELEASE\(tokens\)/ {
            skip = 0
            done++
            printf "%s", close_arrays
            print "    }"
            next
        }
        !skip { print }
        END {
            if (alloc != 1 || finish != 1 || release != 1 || returned != 1 ||
                start != 1 || generate != 1 || room != 1 || cleanup != 1 ||
                done != 1 || skip || collect) exit 2
        }
    ' native_check_driver.c emit_driver.c > "$work/emit_driver.c"
}
