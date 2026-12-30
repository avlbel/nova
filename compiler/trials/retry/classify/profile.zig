const std = @import("std");
pub const panic = std.debug.no_panic;

const digit = 1;
const upper = 2;
const lower = 4;
const underscore = 8;
const blank = 16;
const word = digit | upper | lower | underscore;

const classes = blk: {
    var table: [256]u8 = @splat(0);
    @memset(table['0' .. '9' + 1], digit);
    @memset(table['A' .. 'Z' + 1], upper);
    @memset(table['a' .. 'z' + 1], lower);
    table['_'] = underscore;
    table[' '] = blank;
    table['\t'] = blank;
    break :blk table;
};

export fn profile(data: [*]const usize, n: usize, out: [*]usize) void {
    var lines: usize = 0;
    var line_len: usize = 0;
    var max_line: usize = 0;
    var last_line: usize = 0;
    var empty_lines: usize = 0;
    var words: usize = 0;
    var word_len: usize = 0;
    var max_word: usize = 0;
    var last_word: usize = 0;
    var digits: usize = 0;
    var capitals: usize = 0;
    var lowercase: usize = 0;
    var underscores: usize = 0;
    var blanks: usize = 0;
    var high: usize = 0;

    for (data[0..n]) |byte| {
        const flags = if (byte < classes.len) classes[byte] else 0;
        const lf = byte == '\n';
        const in_word = flags & word != 0;

        lines += @intFromBool(lf);
        empty_lines += @intFromBool(lf and line_len == 0);
        if (lf) last_line = line_len;
        line_len = if (lf) 0 else line_len + 1;
        max_line = @max(max_line, line_len);

        words += @intFromBool(in_word and word_len == 0);
        if (!in_word and word_len != 0) last_word = word_len;
        word_len = if (in_word) word_len + 1 else 0;
        max_word = @max(max_word, word_len);

        digits += @intFromBool(flags & digit != 0);
        capitals += @intFromBool(flags & upper != 0);
        lowercase += @intFromBool(flags & lower != 0);
        underscores += @intFromBool(flags & underscore != 0);
        blanks += @intFromBool(flags & blank != 0);
        high += @intFromBool(byte >= 128);
    }

    out[0..16].* = .{
        n,         lines,       line_len, max_line,  last_line, empty_lines,
        words,     word_len,    max_word, last_word, digits,    capitals,
        lowercase, underscores, blanks,   high,
    };
}
