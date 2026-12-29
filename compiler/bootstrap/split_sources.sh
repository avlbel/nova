# Private owner/counter builds only. Run after the ordinary source collector.
split_phase_pair() {
    local work=$1
    [[ -d $work && ! $work -ef . && ! -L $work/phase-pair.nova ]] || return 2
    # Derive both signatures and bodies from the checked source. Only the
    # mutable result of call_ranges needs a fresh local in the second part.
    awk '
        /^fn profile_steps\(/ { signature = 1; profiles++ }
        signature {
            header = header $0 "\n"
            if (/\) -> Step \{$/) {
                first = header
                sub(/profile_steps/, "profile_begin", first)
                cut = index(first, ", ranges: &mut Array<CallRange>,")
                if (!cut || !index(substr(first,1,cut), "work: &mut Array<Active>")) exit 2
                print substr(first,1,cut-1) ") -> Step {"
                sub(/profile_steps/, "profile_finish", header)
                if (!sub(/, pending: &mut Array<Pending>/, "", header) ||
                    !sub(/work: &mut Array<Active>, /, "", header)) exit 2
                signature = 0
            }
            next
        }
        $0 == "    let n = tokens.len" { length_line = $0; sizes++ }
        /^    step = bind_names\(/ { bindings++ }
        /^    let plan = CallBudget / {
            if (bindings != 1 || sizes != 1 || previous != "    if step.status != 0 { return step }") exit 2
            print "    return step"
            print "}"
            print ""
            printf "%s", header
            print length_line
            cuts++
        }
        /^    step = call_ranges\(/ {
            if (cuts != 1) exit 2
            sub(/step =/, "var step =")
            graphs++
        }
        /^    return check_profile\(/ { checks++ }
        /^fn profile_accept\(/ { accepts++ }
        { print; previous = $0 }
        END {
            if (profiles != 1 || signature || sizes != 1 || bindings != 1 ||
                cuts != 1 || graphs != 1 || checks != 1 || accepts != 1) exit 2
        }
    ' native_check.nova > "$work/phase-pair.nova" || return 2
}

split_sources() {
    local work=$1
    [[ -f $work/generator.nova && ! $work -ef . && ! -L $work/emit_driver.c ]] || return 2

    split_phase_pair "$work" || return 2
    # Replace compile() alone. Keep the emitter preamble and main byte for byte.
    awk '
        FNR == NR {
            if (/^static int compile\(/) replacement++
            body = body $0 "\n"
            next
        }
        /^static int compile\(NString text, size_t capacity, bool diagnostics\) \{$/ {
            if (replacement != 1 || starts || mains) exit 2
            starts++
            inside = 1
            printf "%s", body
            next
        }
        inside { if ($0 == "}") inside = 0; next }
        /^int main\(int argc, char \*\*argv\) \{$/ { mains++ }
        { print }
        END { if (inside || starts != 1 || mains != 1) exit 2 }
    ' split_body.c emit_driver.c > "$work/emit_driver.c" || return 2
    cat "$work/phase-pair.nova" >> "$work/generator.nova"
}
