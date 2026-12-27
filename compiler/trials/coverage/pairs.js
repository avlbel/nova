// Diagnostic for the two historical P3 archives, not a change to the scoring rule.
// Run from compiler/trials/coverage. No native program is built or executed.
"use strict";
const {readFileSync} = require("node:fs");
const orders = ["random", "grouped"];
const limits = [1.10, 1.25];

function check(condition, message) {
    if (!condition) throw new Error(message);
}

// These archives contain plain, unquoted ASCII fields only.
function table(path, header, size) {
    const lines = readFileSync("../" + path + ".csv", "utf8").trimEnd().split(/\r?\n/);
    check(lines.shift() === header && lines.length === size, path);
    const fields = header.split(",");
    return lines.map(line => {
        check(!line.includes('"'), "unsupported CSV quotes");
        const values = line.split(",");
        check(fields.length === values.length, "field count");
        return Object.fromEntries(fields.map((k, i) => [k, values[i]]));
    });
}

function nat(s) {
    check(/^(0|[1-9][0-9]*)$/.test(s) && Number.isSafeInteger(+s), "expected integer");
    return +s;
}

function readTimes(trial, count) {
    const path = trial + "/native/";
    const builds = table(path + "builds", "name,module,mode,ns,size,source,driver,binary", count);
    const groups = new Map();
    for (const {name, module, mode, ns, size} of builds) {
        check(nat(ns) && nat(size) && !groups.has(name), name);
        check(name === mode + "_" + module ||
              (mode === "nova" && name.startsWith("nova_" + module + "_")), "name");
        groups.set(name, {random: [], grouped: []});
    }
    const header = "round,position,name,order,flip,ns_c,ns_app,peak_c,peak_app";
    const times = table(path + "timing", header, 60 * count);
    times.forEach((row, i) => {
        const round = nat(row.round), flip = nat(row.flip);
        check(round === Math.floor(i / (2 * count)) && nat(row.position) === i % (2 * count),
              "round or position");
        check(groups.has(row.name) && orders.includes(row.order) && flip <= 1, "key");
        const cell = groups.get(row.name)[row.order];
        check(cell.length === round, "missing or repeated cell");
        check(nat(row.ns_c) && nat(row.ns_app) && nat(row.peak_c) && nat(row.peak_app), "zero");
        cell.push({round, flip, ratio: +row.ns_app / +row.ns_c, peak: +row.peak_app});
    });
    return groups;
}

function median(sorted) {
    const middle = sorted.length / 2;
    return (sorted[middle - 1].ratio + sorted[middle].ratio) / 2;
}

function cell(rows) {
    const sorted = rows.slice().sort((a, b) => a.ratio - b.ratio);
    const ab = sorted.filter(r => !r.flip), ba = sorted.filter(r => r.flip);
    check(ab.length === 15 && ba.length === 15, "unbalanced orientations");
    const drops = [];
    for (const a of ab) {
        for (const b of ba) {
            const remaining = sorted.filter(r => r !== a && r !== b);
            check(remaining.length === 28, "pair count");
            drops.push(median(remaining));
        }
    }
    return {base: median(sorted), low: Math.min(...drops), high: Math.max(...drops),
            peak: Math.max(...rows.map(r => r.peak)),
            below: limits.map(t => drops.filter(r => r <= t).length)};
}

function stats(random, grouped, i) {
    const limit = limits[i];
    const peak = Math.max(random.peak, grouped.peak);
    const pass = (a, b) => a <= limit && b <= limit && peak <= 32768;
    const base = pass(random.base, grouped.base);
    function flips(n, total) {
        return base ? total - n : n;
    }
    const r = random.below[i], g = grouped.below[i];
    const first = pass(0, grouped.base) ? r : 0;
    const second = pass(random.base, 0) ? g : 0;
    const both = peak <= 32768 ? r * g : 0;
    const single = flips(first + second, 450), double = flips(both, 225 * 225);
    return {base, single, double, flips: single + double};
}

function analyze(groups) {
    const results = new Map();
    for (const [name, data] of groups) {
        const [r, g] = orders.map(k => cell(data[k]));
        const thresholds = limits.map((_, i) => stats(r, g, i));
        results.set(name, {random: r, grouped: g, thresholds});
    }
    return results;
}

function weaveOwners(archive) {
    const costs = table("weave/costs",
        "seat,arm,block,order,commands,received,sent,total,reading,search,denials,reports,quiz,spec,first_ns,prep_ns,total_ns", 16);
    const checks = table("weave/checks",
        "seat,arm,stage,module,sha256,status,required,other,outside,unknown,stopped,refusal,bound,tier", 64);
    const programs = new Map(), owners = [];
    const amounts = {};
    for (const [i, row] of costs.entries()) {
        const {seat, arm} = row;
        check(seat === String.fromCharCode(65 + i) && nat(row.block) === Math.floor(i / 4), "seat");
        check(/^(plain|mixed)_(tests|fold)$/.test(arm), "arm");
        check(nat(row.total) === nat(row.received) + nat(row.sent), "cost");
        amounts[arm] = (amounts[arm] || 0) + nat(row.total);
        for (const m of ["A", "B"]) {
            const matches = checks.filter(c => c.seat === seat && c.module === m && c.stage === "final");
            check(matches.length === 1 && matches[0].arm === arm && matches[0].status === "ok", "final");
            check(/^[0-9a-f]{64}$/.test(matches[0].sha256), "expression hash");
            const key = [m, arm.split("_")[0], matches[0].sha256].join("/");
            if (!programs.has(key)) programs.set(key, "nova_" + m + "_" + seat);
            const name = programs.get(key);
            check(archive.has(name), name);
            owners.push({seat, arm, name});
        }
    }
    check(programs.size === 8 && Object.keys(amounts).length === 4, "ledger");
    return {owners, amounts};
}

function prices(archive, ledger, index) {
    const {owners, amounts} = ledger;
    const names = [...new Set(owners.map(r => r.name))];
    const rows = names.map(name => archive.get(name).thresholds[index]);
    const variable = names.filter((_, i) => rows[i].flips);
    const scenarios = [];
    // Flip programs, never individual authors. All original results remain admissible.
    for (let mask = 0; mask < 2 ** variable.length; ++mask) {
        const changed = variable.filter((_, i) => mask & (1 << i));
        const wins = names.filter((name, i) => rows[i].base !== changed.includes(name));
        const arms = {};
        for (const [arm, cost] of Object.entries(amounts)) {
            const passes = owners.filter(r => r.arm === arm && wins.includes(r.name)).length;
            arms[arm] = {cost, passes, price: passes ? cost / passes : null};
        }
        scenarios.push({changed, arms});
    }
    return scenarios;
}

function display(trial, archive) {
    const rounded = x => x.toFixed(7);
    for (const [name, row] of archive) {
        const fields = [trial, name, Math.max(row.random.peak, row.grouped.peak)];
        for (const cell of [row.random, row.grouped])
            fields.push(...[cell.base, cell.low, cell.high].map(rounded));
        for (const st of row.thresholds) fields.push(+st.base, st.single, st.double);
        console.log(fields.join(","));
    }
}

// Exercise a real flip, the inclusive boundary, the memory cut and a shared
// binary. A stable historical archive alone cannot cover these branches.
function controls() {
    const sample = f => cell(Array.from({length: 30}, (_, i) =>
        ({flip: i % 2, ratio: f(i), peak: 32768})));
    const near = sample(i => i < 15 ? 1 : 1.2);
    const stable = sample(() => 1.10);
    check(near.low === 1 && near.high === 1.2 && near.base === 1.10, "bounds");
    const result = stats(near, stable, 0);
    // Eight even and seven odd low values. Removing two of them loses the pass.
    check(result.base && result.single === 56 && result.double === 56 * 225, "flip");
    const high = stats({...near, peak: 32769}, stable, 0);
    check(!high.base && high.single === 0 && high.double === 0, "peak");
    const shared = new Map([["shared", {thresholds: [result]}]]);
    const changes = prices(shared, {
        owners: ["a", "b"].map(arm => ({arm, name: "shared"})),
        amounts: {a: 300, b: 200}
    }, 0);
    check(changes.length === 2 && changes[0].arms.a.price === 300 &&
          changes[1].arms.a.price === null && changes[1].arms.b.price === null, "shared");
}

// Supplemental diagnostic. Count balanced subsamples by their central two
// order statistics, including all choices of distinct observations tied in time.
function choose(n, k) {
    if (k < 0 || k > n) return 0;
    let v = 1;
    for (let i = 1; i <= k; ++i) v = v * (n - i + 1) / i;
    return v;
}

function balanced(rows, take) {
    const n = rows.length;
    const sorted = rows.slice().sort((x, y) => x.ratio - y.ratio);
    const prefix = [0];
    for (const row of sorted) prefix.push(prefix[prefix.length - 1] + row.flip);
    const ways = (size, ones, k) => choose(ones, k) * choose(size - ones, take - 1 - k);
    let total = 0;
    const passes = limits.map(() => 0);
    for (let i = take - 1; i < n - take; ++i) {
        for (let j = i + 1; j <= n - take; ++j) {
            // Sorted rows i,j are included. Nothing between them is chosen.
            // Each outer side has take-1 rows, with take ones overall.
            const rest = take - sorted[i].flip - sorted[j].flip;
            let weight = 0;
            for (let k = 0; k < take; ++k)
                weight += ways(i, prefix[i], k) *
                    ways(n - 1 - j, prefix[n] - prefix[j + 1], rest - k);
            total += weight;
            const ratio = (sorted[i].ratio + sorted[j].ratio) / 2;
            limits.forEach((t, h) => { if (ratio <= t) passes[h] += weight; });
        }
    }
    check(total > 0 && total === choose(prefix[n], take) * choose(n - prefix[n], take),
          "subsample count");
    const counts = [0, 0];
    const first = rows.filter(r => ++counts[r.flip] <= take);
    return {total, passes, first: median(first.sort((x, y) => x.ratio - y.ratio))};
}

function shorter(groups, full) {
    const result = new Map();
    for (const [name, data] of groups) {
        const [r, g] = orders.map(k => balanced(data[k], 10));
        const old = full.get(name);
        const memory = Math.max(old.random.peak, old.grouped.peak) <= 32768;
        const total = r.total * g.total;
        check(r.total === 9018009 && g.total === 9018009 && Number.isSafeInteger(total), "joint");
        const thresholds = limits.map((t, i) => {
            const base = old.thresholds[i].base;
            const first = memory && r.first <= t && g.first <= t;
            const random = r.passes[i], grouped = g.passes[i];
            const wins = memory ? random * grouped : 0;
            const flips = base ? total - wins : wins;
            // prices() includes the original vector of decisions. Ensure it is attainable.
            check(flips < total && (first === base || flips > 0), "unattainable baseline");
            return {base, first, random, grouped, flips};
        });
        result.set(name, {thresholds});
    }
    return result;
}

function showShort(trial, archive) {
    for (const [name, row] of archive) {
        const fields = [trial, name];
        for (const st of row.thresholds)
            fields.push(+st.base, +st.first, st.random, st.grouped, st.flips);
        console.log(fields.join(","));
    }
}

function testCounts() {
    // All masks on a short, uneven series. Force ties and exact cutoffs.
    const rows = [1.1, 1.0, 1.2, 1.1, 1.4, 1.0, 1.1, 1.25, 1.5].map((ratio, i) =>
        ({ratio, flip: i % 2}));
    for (let take = 1; take <= 4; ++take) {
        const answer = balanced(rows, take);
        const actual = limits.map(() => 0);
        let total = 0;
        for (let mask = 0; mask < 2 ** rows.length; ++mask) {
            const chosen = rows.filter((_, i) => mask & (1 << i));
            if (chosen.length !== take * 2 || chosen.filter(x => x.flip).length !== take) continue;
            const ratio = median(chosen.sort((a, b) => a.ratio - b.ratio));
            limits.forEach((t, i) => { if (ratio <= t) ++actual[i]; });
            ++total;
        }
        check(total === answer.total && actual.every((v, i) => v === answer.passes[i]), "masks");
    }
}

controls();
testCounts();
const pickData = readTimes("pick", 20), weaveData = readTimes("weave", 18);
const pick = analyze(pickData), weave = analyze(weaveData);
const ledger = weaveOwners(weave);
const args = process.argv.slice(2);
if (!args.length) {
    console.log("trial,name,peak_kib,random,r_min,r_max,grouped,g_min,g_max,pass110,one110,both110,pass125,one125,both125");
    display("pick", pick);
    display("weave", weave);
} else if (args.length === 1 && args[0] === "--twenty") {
    console.log("trial,name,base110,first110,r_pass110,g_pass110,flips110,base125,first125,r_pass125,g_pass125,flips125");
    showShort("pick", shorter(pickData, pick));
    showShort("weave", shorter(weaveData, weave));
} else {
    check(args.length === 1 && ["--prices", "--twenty-prices"].includes(args[0]), "invalid option");
    const archive = args[0] === "--prices" ? weave : shorter(weaveData, weave);
    for (const [i, limit] of limits.entries()) {
        for (const scenario of prices(archive, ledger, i))
            console.log(JSON.stringify({limit, ...scenario}));
    }
}
