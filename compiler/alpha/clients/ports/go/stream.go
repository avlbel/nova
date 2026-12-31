// Pure Go stream clients. build.sh supplies the constants task and block.
package main

import (
	"io"
	"os"
	"strconv"
)

type state struct {
	pending             bool // in whitespace, after a slash, inside a word or after CR
	haveLast            bool
	last                byte
	matches             uint64
	lines, words, bytes uint64
}

// The driver calls process with an empty input once, at clean EOF.
func (s *state) process(src, dst []byte) []byte {
	switch task {
	case 1: // S: collapse runs of horizontal whitespace.
		space := s.pending
		for _, c := range src {
			if c == ' ' || c == '\t' {
				if !space {
					dst = append(dst, ' ')
				}
				space = true
			} else {
				dst = append(dst, c)
				space = false
			}
		}
		s.pending = space
	case 2: // U: decode three escape sequences, preserving other pairs.
		slash := s.pending
		for _, c := range src {
			if slash {
				switch c {
				case 'n':
					c = '\n'
				case 't':
					c = '\t'
				case '\\':
				default:
					dst = append(dst, '\\')
				}
				slash = false
			} else if c == '\\' {
				slash = true
				continue
			}
			dst = append(dst, c)
		}
		if len(src) == 0 && slash {
			dst = append(dst, '\\')
		}
		s.pending = slash
	case 3: // N: include the adjacent pair spanning two blocks.
		if len(src) == 0 {
			dst = strconv.AppendUint(dst, s.matches, 10)
			return append(dst, '\n')
		}
		count := s.matches
		if s.haveLast && src[0] == s.last {
			count++
		}
		for i := 1; i < len(src); i++ {
			if src[i-1] == src[i] {
				count++
			}
		}
		s.matches, s.haveLast, s.last = count, true, src[len(src)-1]
	case 4: // W: six ASCII separators, no Unicode classification.
		if len(src) == 0 {
			dst = strconv.AppendUint(dst, s.lines, 10)
			dst = strconv.AppendUint(append(dst, ' '), s.words, 10)
			dst = strconv.AppendUint(append(dst, ' '), s.bytes, 10)
			return append(dst, '\n')
		}
		lines, words, inside := s.lines, s.words, s.pending
		for _, c := range src {
			if c == '\n' {
				lines++
			}
			next := c != ' ' && (c < 9 || c > 13)
			if next && !inside {
				words++
			}
			inside = next
		}
		s.lines, s.words, s.pending = lines, words, inside
		s.bytes += uint64(len(src))
	case 5: // R: keep a pending CR until the following byte is known.
		cr := s.pending
		for _, c := range src {
			if cr && c != '\n' {
				dst = append(dst, '\r')
			}
			cr = c == '\r'
			if !cr {
				dst = append(dst, c)
			}
		}
		if len(src) == 0 && cr {
			dst = append(dst, '\r')
		}
		s.pending = cr
	}
	return dst
}

func emit(buf []byte) {
	if len(buf) > 4097 {
		panic("output capacity exceeded")
	}
	if len(buf) != 0 {
		n, err := os.Stdout.Write(buf)
		if err != nil || n != len(buf) {
			os.Exit(1)
		}
	}
}

func main() {
	var s state
	var input [block]byte
	var output [8192]byte
	for {
		n, err := io.ReadFull(os.Stdin, input[:])
		if err != nil && err != io.EOF && err != io.ErrUnexpectedEOF {
			os.Exit(1)
		}
		if n != 0 {
			emit(s.process(input[:n], output[:0]))
		}
		if err != nil {
			emit(s.process(nil, output[:0]))
			return
		}
	}
}
