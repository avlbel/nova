fn channel(code: u64) -> u64 { code % 65 }
fn slot(x: u64) -> u64 { x * 3 }
fn encode(code: u64) -> u64 { slot(channel(code)) + 1 }

#[cfg(not(direct))]
type Cell = u64;

// The driver supplies two live, aligned arrays of the stated lengths.
#[no_mangle]
pub unsafe extern "C" fn run(p: *const u64, n: usize, q: *const u64, m: usize) -> u64 {
    if m < 194 { return 0; }
    let events = std::slice::from_raw_parts(p, n);
    let weights = std::slice::from_raw_parts(q, m);
    #[cfg(direct)]
    { events.iter().map(|&x| weights[encode(x) as usize]).sum() }
    #[cfg(not(direct))]
    {
        let mut ids = Vec::with_capacity(n);
        for &code in events { ids.push(encode(code) as Cell); }
        ids.iter().map(|&id| weights[id as usize]).sum()
    }
}
