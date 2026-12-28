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
    # ENVIRON keeps literal backslashes in installation paths (awk -v unescapes).
    STAGE="$d" awk '
        BEGIN {
            final=ENVIRON["STAGE"] "/packed"
            audit=ENVIRON["STAGE"] "/audit"
        }
        NR == FNR {
            raw[NR]=$0
            bytes+=length($0)+1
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
                sub(/^[ \t]+/, "", s)
                print ((i in keep) ? raw[i] : s) > final
                # Independently detect a new location format missed by match().
                # If full input cannot fit, vary only unmarked probe lines.
                if (bytes<=131072) print raw[i] > audit
                else print ((!(i in keep) && width[i]>0) ? " " s : s) > audit
            }
            print (bytes<=131072 ? "packed.c" : "probe.c") > (ENVIRON["STAGE"] "/reference")
        }
    ' "$d/lines" "$d/probe.c" > "$d/expected.c" || return $?
    "$seed" --diagnostics=json < "$d/packed" > "$d/packed.c" || return $?
    cmp "$d/expected.c" "$d/packed.c" >&2 || return $?
    "$seed" --diagnostics=json < "$d/audit" > "$d/audit.c" || return $?
    local reference
    read -r reference < "$d/reference" || return $?
    cmp "$d/$reference" "$d/audit.c" >&2 || return $?
    cat "$d/packed"
)
