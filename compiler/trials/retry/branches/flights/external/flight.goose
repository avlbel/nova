struct Flight {
    hour: u64,
    miles: u64
}

export fn report(rows: const Flight[:], totals: u64[:]) {
    var i: i64 = 0;
    while i < rows.len {
        let flight = rows[i];
        let h = ((flight.hour + 5) % 24) as! i64;
        if flight.miles < 500 {
            totals[h + 24] += 1;
        } else if flight.miles < 1000 {
            totals[h + 48] += 1;
        } else {
            totals[h + 72] += 1;
            totals[h] += flight.miles;
        }
        i += 1;
    }
}
