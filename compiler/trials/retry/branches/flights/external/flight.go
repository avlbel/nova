package main

// #include "flight.h"
import "C"

import "unsafe"

//export go_report
func go_report(rows *C.Flight, n C.size_t, totals *C.size_t) {
	out := unsafe.Slice(totals, 96)
	for _, row := range unsafe.Slice(rows, n) {
		h := (row.hour + 5) % 24
		switch {
		case row.miles < 500:
			out[h+24]++
		case row.miles < 1000:
			out[h+48]++
		default:
			out[h+72]++
			out[h] += row.miles
		}
	}
}

func main() {}
