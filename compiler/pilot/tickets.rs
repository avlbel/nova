struct Job {
    value: usize,
    generation: u32,
}

pub fn tickets(n: usize, seed: usize) -> usize {
    let mut jobs = Vec::with_capacity(n);
    let mut saved = Vec::with_capacity(n);
    for i in 0..n {
        jobs.push(Job { value: (i * 13 + seed) % 1009, generation: 1 });
        saved.push((i, 1));
    }
    for i in (0..n).step_by(2 + seed % 7) {
        let job = &mut jobs[i];
        job.generation += 1;
        job.value = seed + i;
    }
    let mut sum = 0;
    for (i, (slot, generation)) in saved.into_iter().enumerate() {
        let job = &jobs[slot];
        if job.generation == generation {
            sum += (i + 1) * job.value;
        }
    }
    sum
}
