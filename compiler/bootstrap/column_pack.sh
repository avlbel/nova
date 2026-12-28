# Only for the final private generator assembled from the B4 sources.
# Argument 3 must be a fresh working directory. Publish via stdout on success.
column_pack() (
    set -euo pipefail
    export LC_ALL=C
    local seed=$1 raw=$2 d=$3
    mkdir "$d" || return $?
    # Check every terminator, including the final LF. Work with ASCII indentation.
    awk '/\r/ {exit 2} {print} END {if (!NR) exit 2}' "$raw" > "$d/lines" || return $?
    cmp "$raw" "$d/lines" >&2 || return $?
    awk '{sub(/^[ \t]+/, ""); print}' "$d/lines" > "$d/probe" || return $?
    "$seed" --diagnostics=json < "$d/probe" > "$d/probe.c" || return $?
    test -s "$d/probe.c" || return $?
    # arithmetic.nova emits ,"line:column"). The source string encoder uses
    # octal byte escapes. Restore entire lines of indentation, not C text.
    awk -v final="$d/packed" '
        NR == FNR {
            raw[NR]=$0
            width[NR]=match($0,/[^ \t]/)-1
            count=NR
            next
        }
        {
            s=$0
            while (match(s,/,"[0-9]+:[0-9]+"\)/)) {
                site=substr(s,RSTART+2,RLENGTH-4)
                prefix=substr(s,1,RSTART-1)
                s=substr(s,RSTART+RLENGTH)
                split(site,p,":")
                line=p[1]+0
                col=p[2]+0
                if (line<1 || line>count || width[line]<0 ||
                    col<1 || col+width[line]>length(raw[line])) exit 2
                keep[line]=1
                printf "%s,\"%d:%d\")", prefix,line,col+width[line]
            }
            print s
        }
        END {
            for (i=1; i<=count; i++) {
                s=raw[i]
                if (!(i in keep)) sub(/^[ \t]+/, "", s)
                print s > final
            }
        }
    ' "$d/lines" "$d/probe.c" > "$d/expected.c" || return $?
    "$seed" --diagnostics=json < "$d/packed" > "$d/packed.c" || return $?
    cmp "$d/expected.c" "$d/packed.c" >&2 || return $?
    cat "$d/packed"
)
