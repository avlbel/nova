export fn filter_words(data: [*]u64, n: usize) usize {
    const words = data[0..n];
    var write: usize = 0;
    for (words) |item| {
        if (item != 0) {
            words[write] = item;
            write += 1;
        }
    }
    return write;
}
