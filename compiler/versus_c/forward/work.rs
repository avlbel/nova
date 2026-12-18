#[repr(C)]
pub struct Row {
    a: usize,
    b: usize,
}

// The harness supplies initialized, suitably aligned, immutable storage.
#[no_mangle]
pub unsafe extern "C" fn run(n: usize, _data: *const u8) -> usize {
    #[cfg(scan)]
    return (0..n).map(|i| (i + 61) % 251).sum();

    #[cfg(scratch)]
    return (0..n)
        .map(|i| (0..256).map(|j| (i + j + 61) % 251).sum::<usize>())
        .sum();

    #[cfg(any(sign, range))]
    let xs = std::slice::from_raw_parts(_data.cast::<i32>(), n);
    #[cfg(sign)]
    return xs.iter().filter(|&&x| x > 0).count();
    #[cfg(range)]
    return xs.iter().filter(|&&x| (0..7).contains(&x)).count();

    #[cfg(wide)]
    return std::slice::from_raw_parts(_data.cast::<usize>(), n)
        .iter()
        .filter(|&&x| (4..11).contains(&x))
        .count();

    #[cfg(any(cells, flights))]
    let rows = std::slice::from_raw_parts(_data.cast::<Row>(), n);
    #[cfg(cells)]
    return rows.iter().filter(|r| r.a >= 4 && r.b >= 8).count();

    #[cfg(flights)]
    {
        let mut totals = [0; 24];
        for row in rows {
            if row.b >= 1000 {
                totals[row.a] += row.b;
            }
        }
        totals.iter().enumerate().map(|(i, v)| (i + 1) * v).sum()
    }
}
