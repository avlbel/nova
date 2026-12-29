#[derive(Default)]
struct Profile {
    lf: usize,
    line: usize,
    max_line: usize,
    last_line: usize,
    empty_lines: usize,
    words: usize,
    word: usize,
    max_word: usize,
    last_word: usize,
    digits: usize,
    upper: usize,
    lower: usize,
    underscores: usize,
    spaces: usize,
    high: usize,
}

impl Profile {
    fn step(&mut self, b: usize) {
        if b == 10 {
            self.lf += 1;
            self.empty_lines += usize::from(self.line == 0);
            self.last_line = self.line;
            self.line = 0;
        } else {
            self.line += 1;
            self.max_line = self.max_line.max(self.line);
        }

        let digit = (48..=57).contains(&b);
        let upper = (65..=90).contains(&b);
        let lower = (97..=122).contains(&b);
        let underscore = b == 95;
        self.digits += usize::from(digit);
        self.upper += usize::from(upper);
        self.lower += usize::from(lower);
        self.underscores += usize::from(underscore);
        self.spaces += usize::from(matches!(b, 9 | 32));
        self.high += usize::from(b >= 128);

        if digit || upper || lower || underscore {
            self.words += usize::from(self.word == 0);
            self.word += 1;
            self.max_word = self.max_word.max(self.word);
        } else if self.word != 0 {
            self.last_word = self.word;
            self.word = 0;
        }
    }
}

fn scan(data: &[usize]) -> [usize; 16] {
    let mut p = Profile::default();
    for &b in data {
        p.step(b);
    }
    [
        data.len(), p.lf, p.line, p.max_line, p.last_line, p.empty_lines,
        p.words, p.word, p.max_word, p.last_word,
        p.digits, p.upper, p.lower, p.underscores, p.spaces, p.high,
    ]
}

/// # Safety
/// При n > 0 data указывает на срез из n слов usize со значениями 0..=255.
/// Для out нужны 16 выровненных слов usize, доступных для записи.
#[no_mangle]
pub unsafe extern "C" fn profile(data: *const usize, n: usize, out: *mut usize) {
    let bytes = if n == 0 {
        &[]
    } else {
        unsafe { std::slice::from_raw_parts(data, n) }
    };
    let result = scan(bytes);
    unsafe { out.cast::<[usize; 16]>().write(result) }
}
