struct Token { start: i64, end: i64, row: i64, column: i64, kind: i64 }

fn nl(x: u8) -> bool { return x == 10 || x == 13; }
fn alpha(x: u8) -> bool {
    return x == 95 || (x >= 65 && x <= 90) || (x >= 97 && x <= 122);
}
fn digit(x: u8) -> bool { return x >= 48 && x <= 57; }
fn lead(x: u8) -> bool { return x < 128 || x >= 192; }
fn pair(x: u8, y: u8) -> bool {
    if y == 61 { return x == 33 || x == 61 || x == 60 || x == 62; }
    return (x == 45 && y == 62) || ((x == 124 || x == 38) && x == y);
}

export fn lex(input: const u8[:], output: Token[:]) -> i64 {
    var used: i64 = 0;
    var row: i64 = 1;
    var col: i64 = 1;
    var depth: i64 = 0;
    var i: i64 = 0;
    let n = input.len;
    var quotes = true;
    while true {
        let start = i;
        if i == n || nl(input[i]) {
            if i < n {
                i += 1;
                if input[start] == 13 && i < n && input[i] == 10 { i += 1; }
            }
            if depth == 0 {
                if used == output.len { return -1; }
                output[used] = Token { start: start, end: i, row: row, column: col, kind: 1 };
                used += 1;
            }
            if start == n { break; }
            row += 1;
            col = 1;
            quotes = true;
            continue;
        }
        let c = input[i];
        i += 1;
        let at = col;
        col += 1;
        if c == 32 || c == 9 { continue; }
        if c == 47 && i < n && input[i] == 47 {
            while i < n && !nl(input[i]) {
                if lead(input[i]) { col += 1; }
                i += 1;
            }
            continue;
        }
        if alpha(c) {
            while i < n && (alpha(input[i]) || digit(input[i])) { i += 1; }
            col += i - start - 1;
        } else if digit(c) {
            while i < n && digit(input[i]) { i += 1; }
            col += i - start - 1;
        } else if c == 34 && quotes {
            quotes = false;
            var escaped = false;
            var j = i;
            var width: i64 = 0;
            while j < n && !nl(input[j]) {
                let b = input[j];
                if lead(b) { width += 1; }
                if b == 34 && !escaped {
                    i = j + 1;
                    col += width;
                    quotes = true;
                    break;
                }
                escaped = b == 92 && !escaped;
                j += 1;
            }
        } else if c >= 128 {
            while i < n && !lead(input[i]) { i += 1; }
        } else if c == 40 || c == 91 {
            depth += 1;
        } else if c == 41 || c == 93 {
            depth -= 1;
        } else if i < n && pair(c, input[i]) {
            i += 1;
            col += 1;
        }
        if used == output.len { return -1; }
        output[used] = Token { start: start, end: i, row: row, column: at, kind: 0 };
        used += 1;
    }
    if used == output.len { return -1; }
    output[used] = Token { start: n, end: n, row: 0, column: 0, kind: 2 };
    return used + 1;
}

fn main() {}
