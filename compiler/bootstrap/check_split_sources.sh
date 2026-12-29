# Research driver only. Share the phase calls and lifetimes with split emit.
check_split_driver() {
    awk '
        FNR == NR {
            if (/^    S_Step step = fn_profile_begin\(/) { if (stage++!=0) exit 2; state=1 }
            if (/^    RELEASE\(answers\);$/) { if (stage++!=2) exit 2; state=2 }
            if (state==1) calls = calls $0 "\n"
            if (state==2) releases = releases $0 "\n"
            if (/^    RELEASE\(codes\);$/) { if (stage++!=1) exit 2; state=0 }
            if (/^    RELEASE\(tokens\);$/) { if (stage++!=3) exit 2; state=0 }
            if (/^        step = fn_profile_finish\(/) if (stage!=1 || ++finishes!=1) exit 2
            next
        }
        /^    ARRAY\(ranges, / { if (stage++!=4) exit 2; skip=1; printf "%s", calls }
        /^    int status = fn_profile_accept\(/ { if (stage++!=5) exit 2; skip=0 }
        /^    RELEASE\(info\);$/ { if (stage++!=6) exit 2; skip=1; printf "%s", releases }
        /^    return status;$/ { if (stage++!=7) exit 2; skip=0 }
        !skip { print }
        END {
            if (stage!=8 || finishes!=1 || skip || state ||
                calls !~ /fn_profile_finish/ || releases !~ /RELEASE\(info\)/) exit 2
        }
    ' split_body.c native_check_driver.c
}

# Reuse the fragment from split emit when both options are enabled.
check_split_sources() {
    local work=$1
    if [[ ${2:-} != split ]]; then
        source ./split_sources.sh
        split_phase_pair "$work" || return 2
    fi
    [[ -s $work/common.nova && -s $work/phase-pair.nova && ! $work -ef . &&
       ! -L $work/native_check_driver.c && ! -L $work/check.nova ]] || return 2
    check_split_driver > "$work/native_check_driver.c" || return 2
    cat "$work/common.nova" "$work/phase-pair.nova" > "$work/check.nova"
}
