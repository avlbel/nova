package main

// #include <stdint.h>
import "C"
import "unsafe"

//export batch
func batch(n C.size_t, xs *C.int32_t, dst *C.size_t) {
	values := unsafe.Slice(xs, int(n))
	var low, later C.size_t
	for i, x := range values {
		if x < 0 {
			low++
		}
		if i > 1 && x < 0 {
			later++
		}
	}
	*dst = low + later
}

func main() {}
