# Only for the private, fixed compiler sources. Preserve all line numbers.
pack_owner() {
    awk '/^[[:blank:]]*\/\// {print ""; next} {print}' "$1" > "$2"
}
