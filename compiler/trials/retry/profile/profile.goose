struct Profile {
    bytes: u64, lf: u64, line: u64, max_line: u64, last_line: u64, empty_lines: u64,
    words: u64, word: u64, max_word: u64, last_word: u64,
    digits: u64, upper: u64, lower: u64, underscores: u64, spaces: u64, high: u64
}

fn step(p: Profile&, b: u64) {
    if b == 10 {
        p.lf += 1;
        if p.line == 0 { p.empty_lines += 1; }
        p.last_line = p.line;
        p.line = 0;
    } else {
        p.line += 1;
        if p.line > p.max_line { p.max_line = p.line; }
    }

    let digit = b >= 48 && b <= 57;
    let upper = b >= 65 && b <= 90;
    let lower = b >= 97 && b <= 122;
    let underscore = b == 95;
    if digit { p.digits += 1; }
    if upper { p.upper += 1; }
    if lower { p.lower += 1; }
    if underscore { p.underscores += 1; }
    if b == 32 || b == 9 { p.spaces += 1; }
    if b >= 128 { p.high += 1; }

    if digit || upper || lower || underscore {
        if p.word == 0 { p.words += 1; }
        p.word += 1;
        if p.word > p.max_word { p.max_word = p.word; }
    } else if p.word != 0 {
        p.last_word = p.word;
        p.word = 0;
    }
}

export fn profile_slice(data: const u64[:], dst: u64[:]) {
    var p = Profile { bytes: data.len as u64, .. };
    for b in data { step(p, b); }
    var i: i64 = 0;
    const for <Name, Field> in fields<Profile> {
        dst[i] = p.Field;
        i += 1;
    }
}

fn main() {}
