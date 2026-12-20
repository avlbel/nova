package main

import "C"
import "unsafe"

//export batch
func batch(n C.size_t, xs, dst *C.size_t) {
	var total, alerts C.size_t
	for _, x := range unsafe.Slice(xs, int(n)) {
		k := 3*(x%1009) + 7
		total += k
		if k > 1700 {
			alerts++
		}
	}
	*dst = total + alerts
}

func main() {}
