        /^fn ordered_c\(/ {
            path = fragment
            if (!sub(/nested.nova$/, "wide.nova", path)) exit 2
            while ((getline line < path)>0) print line
            close(path)
            added++
        }
        $0 == "    if end - start > 256 { return false }" {
            print "    if end - start > 256 {"
            print "        return wide_loads(text, &tokens, &nodes, &targets, &info, start, end, &mut out, cap)"
            print "    }"
            gate++
            next
        }
        END {if (added+0 != (unit=="generator") || gate+0 != (unit=="generator")) exit 2}
