package main

import "C"
import "unsafe"

//export batch
func batch(n C.size_t, xs, dst *C.size_t) {
	events := unsafe.Slice(xs, int(n))
	var high, count, hash C.size_t
	for _, x := range events {
		k := x % 251
		if k > high {
			high = k
		}
		if k >= 100 {
			count++
		}
		hash = (hash*31 + k) % 1000003
	}
	*dst = high + count + hash
}

func main() {}
