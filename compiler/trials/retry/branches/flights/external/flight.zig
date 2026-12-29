// Replace the stack trace with a fatal trap. Keep ReleaseSafe checks.
pub const panic = @import("std").debug.no_panic;

const Flight = extern struct {
    hour: usize,
    miles: usize,
};

export fn aggregate(rows: [*]const Flight, n: usize, totals: *[96]usize) void {
    for (rows[0..n]) |flight| {
        const h = (flight.hour + 5) % 24;
        if (flight.miles < 500) {
            totals[h + 24] += 1;
        } else if (flight.miles < 1000) {
            totals[h + 48] += 1;
        } else {
            totals[h + 72] += 1;
            totals[h] += flight.miles;
        }
    }
}
