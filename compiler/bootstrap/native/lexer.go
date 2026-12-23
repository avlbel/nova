package main

// #include <stdint.h>
import "C"
import "unsafe"

type token struct{ start, end, row, column, kind int }

func nl(c byte) bool    { return c == '\n' || c == '\r' }
func alpha(c byte) bool { return c == '_' || (c|32)-'a' < 26 }
func digit(c byte) bool { return c-'0' < 10 }
func pair(a, b byte) bool {
	switch b {
	case '=':
		return a == '!' || a == '=' || a == '<' || a == '>'
	case '>':
		return a == '-'
	case '&', '|':
		return a == b
	}
	return false
}

func lex(s []byte, out []token) int {
	i, used, row, col, depth := 0, 0, 1, 1, 0
	quotes := true
	for {
		start := i
		if i == len(s) || nl(s[i]) {
			if i < len(s) {
				i++
				if s[start] == '\r' && i < len(s) && s[i] == '\n' {
					i++
				}
			}
			if depth == 0 {
				if used == len(out) {
					return -1
				}
				out[used] = token{start, i, row, col, 1}
				used++
			}
			if start == len(s) {
				break
			}
			row++
			col = 1
			quotes = true
			continue
		}
		c := s[i]
		i++
		at := col
		col++
		switch {
		case c == ' ' || c == '\t':
			continue
		case c == '/' && i < len(s) && s[i] == '/':
			for i < len(s) && !nl(s[i]) {
				if s[i]&192 != 128 {
					col++
				}
				i++
			}
			continue
		case alpha(c):
			for i < len(s) && (alpha(s[i]) || digit(s[i])) {
				i++
			}
			col += i - start - 1
		case digit(c):
			for i < len(s) && digit(s[i]) {
				i++
			}
			col += i - start - 1
		case c == '"' && quotes:
			quotes = false
			escaped := false
			width := 0
			for j := i; j < len(s) && !nl(s[j]); j++ {
				b := s[j]
				if b&192 != 128 {
					width++
				}
				if !escaped && b == '"' {
					quotes = true
					i = j + 1
					col += width
					break
				}
				escaped = !escaped && b == '\\'
			}
		case c >= 128:
			for i < len(s) && s[i]&192 == 128 {
				i++
			}
		case c == '[' || c == '(':
			depth++
		case c == ']' || c == ')':
			depth--
		case i < len(s) && pair(c, s[i]):
			i++
			col++
		}
		if used == len(out) {
			return -1
		}
		out[used] = token{start, i, row, at, 0}
		used++
	}
	if used == len(out) {
		return -1
	}
	out[used] = token{i, i, 0, 0, 2}
	return used + 1
}

//export scan
func scan(p unsafe.Pointer, n C.size_t, out unsafe.Pointer, cap C.size_t) C.size_t {
	return C.size_t(lex(unsafe.Slice((*byte)(p), int(n)), unsafe.Slice((*token)(out), int(cap))))
}

func main() {}
