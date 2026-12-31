        $0 == "                if base != 4 && !(readers && base == 10) && !(mode >= 13 && base == 11) { return false }" {
            print "                let chain = mode == 13 && base == 9 && i >= begin + 2 && nodes[i - 2].kind == 4"
            print "                if base != 4 && !chain && !(readers && base == 10) && !(mode >= 13 && base == 11) { return false }"
            shape++
            next
        }
        $0 == "            if nodes[i - 1].kind == 10 { p.rank = 5 }" {
            print "            if nodes[i - 1].kind == 10 || nodes[i - 1].kind == 9 { p.rank = 5 }"
            rank++
            next
        }
        $0 == "        if temporary || x.kind == 10 || (x.kind == 9 && p.rank == 5) {" {
            print
            if ((getline line) <= 0 || line != "            if atom == 0 { return verdict(5, 0, 0, 0) }") exit 2
            print "            let chain = x.kind == 9 && nodes[i - 1].kind == 9"
            print "            if atom == 0 && !chain { return verdict(5, 0, 0, 0) }"
            order++
            next
        }
        END {if (shape != 1 || rank != 1 || order != 1) exit 2}
