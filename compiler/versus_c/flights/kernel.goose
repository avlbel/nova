struct Flight {
    hour: u64,
    miles: u64
}

export fn report(rows: const Flight[:], totals: u64[:]) {
    var i: i64 = 0;
    while i < rows.len {
        let flight = rows[i];
        if flight.miles >= 1000 {
            totals[flight.hour as! i64] += flight.miles;
        }
        i += 1;
    }
}
