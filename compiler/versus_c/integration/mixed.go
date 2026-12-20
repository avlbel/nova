package main

import "C"
import "unsafe"

//export batch
func batch(n C.size_t, src, dst *C.size_t) {
	xs := unsafe.Slice(src, n)
	steps, seed, width := xs[0], xs[1], xs[2]
	var parents [4096]uint32
	for i := 1; i < int(width); i++ {
		parents[i] = uint32((i + 1) / 2)
	}
	var hash, sum C.size_t
	for j := 0; j < int(steps); j++ {
		seed = (seed*48271 + 1) % 2147483647
		a := seed % width
		if a != 0 && (seed>>16)%4 == 0 {
			parents[a] = uint32(1 + seed/width%a)
		}
		for id := a + 1; id != 0; id = C.size_t(parents[id-1]) {
			hash = (hash*65537 + id) % 1000000007
		}
	}
	weights := xs[3:197]
	for _, v := range xs[197:] {
		sum += weights[v%65*3+1]
	}
	outs := unsafe.Slice(dst, n)
	outs[0], outs[1] = hash, sum
}
func main() {}
