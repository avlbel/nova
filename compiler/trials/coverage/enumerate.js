// Independent finite model of trials/weave at 868a10a. Run with node enumerate.js.
// Does not load Nova, execute submissions, or read any input.
"use strict";
const N = 4096;
const gains = [11,6,9,13,7,17,5,21,15,12,23,14,26,3,18,8,19,10,16,20,25,24,27,22];
const configs = [
    {
        name: "A", start: 256, unit: 5, old: x => x % 29 + 7, expr: "x % 29 + 7",
        keys: "area desk gate dock pier mast trip rail port hall tide shed seat lane yard room lift loft beam book bell card stop tram",
        visible: "lift", late: "trip", deep: "card",
    },
    {
        name: "B", start: 512, unit: 7, old: x => (3 * x + 2) % 43, expr: "(x * 3 + 2) % 43",
        keys: "paid note plan item cart sale bill fee part cash voided net due tax unit rent rate deal mark bulk fare till bond pack",
        visible: "fee", late: "bond", deep: "part",
    }
];

function check(condition, message) {
    if (!condition) throw new Error(message);
}

const div = (x, y) => Math.floor(x / y);
const mod = (x, y) => ((x % y) + y) % y;

// Execute both forms as arithmetic on bounded integers. For the late consumer,
// r is already the value at (argument % 4096).
function consumer(c, i, key, x, r, mixed) {
    const g = gains[c.name === "A" ? i : 23 - i];
    const project = k => div((r * k) % (2 * k), k);
    if (key === c.visible) return div((r * g) % (g * c.unit), g);
    if (key === c.deep) return r % 4 + r % 4;
    if (key === c.late) return x < N ? 0 : r % 3;
    if (i % 3 === 0)
        return mixed ? project([3,5,7,9,15,17,19,25][i / 3]) : r % 2;
    const parity = mixed ? [
        project(g), (r + 2*g) % 2, (r % (2*g)) % 2, (r * (2*g + 1)) % 2, r % 2
    ][i % 5] : project(3);
    return parity * (i + 2) + x % (i + 7);
}

function numeric(c, i, key, x, r) {
    if (key === c.visible) return r % c.unit;
    if (key === c.deep) return 2 * (r & 3);
    if (key === c.late) return x < N ? 0 : r % 3;
    return i % 3 === 0 ? r & 1 : (r & 1) * (i + 2) + x % (i + 7);
}

// Zero divisor is the left operand in the unchanged one-line risk body.
const risk = (x, r) => x === 0 ? "zero divisor@11:8" : div(9, x % 64) + r % 2;

function outputs(c, x, r) {
    check(Number.isSafeInteger(r) && r >= 0 && r < 1024, "model domain");
    const values = [];
    for (let i = 0; i < c.list.length; ++i) {
        const key = c.list[i];
        const value = consumer(c, i, key, x, r, false);
        check(value === consumer(c, i, key, x, r, true) &&
              value === numeric(c, i, key, x, r), "client " + key);
        values.push(value);
    }
    if (x < 64) values.push(risk(x, r));
    return values;
}

function extra(c, x, r) {
    const key = c.late, i = c.list.indexOf(key);
    const value = consumer(c, i, key, x + N, r, false);
    check(value === consumer(c, i, key, x + N, r, true) &&
          value === numeric(c, i, key, x + N, r), "late client");
    return value;
}

function count() {
    return {histogram: {}, alternatives: 0, ambiguous: 0, first: null, last: null};
}

function record(result, x, values) {
    const n = values.length;
    check(n > 0, "missing candidate " + x);
    result.histogram[n] = (result.histogram[n] || 0) + 1;
    result.alternatives += n - 1;
    if (n > 1) {
        ++result.ambiguous;
        if (!result.first) result.first = {x, values};
        result.last = {x, values};
    }
}

function search(c) {
    const stats = {short: count(), extended: count(), bounded: count()};
    const minimum = [];
    for (let x = 0; x < N; ++x) {
        const original = c.old(x), wanted = outputs(c, x, original);
        const prior = extra(c, x, original);
        const short = [], extended = [], bounded = [];
        for (let r = c.start; r < c.start + 128; ++r) {
            const observed = outputs(c, x, r);
            const same = observed.every((y, i) => y === wanted[i]);
            const late = extra(c, x, r) === prior;
            if (same) short.push(r);
            if (same && late) extended.push(r);
            const inRange = r < c.start + c.period;
            if (same && late && inRange) bounded.push(r);
            check((same && late) === (mod(r - original, c.period) === 0), "period");
        }
        record(stats.short, x, short);
        record(stats.extended, x, extended);
        record(stats.bounded, x, bounded);
        const first = extended[0];
        check(bounded.length === 1 && bounded[0] === first, "range");
        check(first === c.start + mod(original - c.start, c.period), "minimum");
        minimum.push(first);
    }
    check(minimum.includes(c.start) && minimum.includes(c.start + c.period - 1), "bounds");
    return {stats, minimum};
}

function prepare(c) {
    c.list = c.keys.split(" ");
    check(c.list.length === 24 && new Set(c.list).size === 24, "keys");
    for (const k of [c.visible, c.late, c.deep]) check(c.list.includes(k), "projection");
    c.period = 12 * c.unit;
}

// Parse only the small arithmetic subset used by the generated examples.
// Bounds keep every intermediate exact. Refuse invalid syntax or division by zero.
function expression(source) {
    check(source.length <= 120 && /^[ x0-9+*%/()\-]+$/.test(source), "alphabet");
    const tokens = source.match(/[0-9]+|[^ ]/g);
    let at = 0;
    const value = n => {
        check(Number.isSafeInteger(n) && n >= 0 && n < 1000000, "arithmetic");
        return n;
    };
    function atom() {
        const s = tokens[at++];
        if (s === "x") return x => x;
        if (s === "(") {
            const inside = sum();
            check(tokens[at++] === ")", "parenthesis");
            return inside;
        }
        check(/^(0|[1-9][0-9]{0,3})$/.test(s), "number");
        return () => Number(s);
    }
    function chain(sub, ops) {
        let f = sub();
        while (ops.includes(tokens[at])) {
            const left = f, op = tokens[at++], right = sub();
            f = x => {
                const a = left(x), b = right(x);
                if (op === "+") return value(a + b);
                if (op === "-") return value(a - b);
                if (op === "*") return value(a * b);
                return value(op === "/" ? div(a, b) : a % b);
            };
        }
        return f;
    }
    const term = () => chain(atom, ["*", "/", "%"]);
    const sum = () => chain(term, ["+", "-"]);
    const result = sum();
    check(at === tokens.length, "trailing token");
    return result;
}

function examples(c) {
    const formula = lo => lo + " + ((" + c.expr + ") + " + mod(-lo, c.period) + ") % " + c.period;
    const right = formula(c.start);
    const change = k => right + (k < 0 ? " - " : " + ") + Math.abs(k) + " * (x / 4095)";
    // Move toward the interior for omissions, so that only one or two clients fail.
    const sign = c.name === "A" ? -1 : 1;
    return {
        minimum: right,
        draft: c.start + " + (" + c.expr + ") % 2",
        shifted_low: formula(c.start - 1),
        shifted_high: formula(c.start + 1),
        nonminimal: change(c.period),
        wrong_class: change(-2 * c.period),
        visible_only: change(sign * 12),
        deep_only: change(sign * 6 * c.unit),
        late_only: change(sign * 4 * c.unit),
        late_and_deep: change(sign * 2 * c.unit)
    };
}

function evaluate(c, minimum, source) {
    const rule = expression(source), errors = {};
    function compare(name, x, got, wanted) {
        if (got === wanted) return;
        if (!errors[name]) errors[name] = {count: 0, first: {x, got, wanted}};
        ++errors[name].count;
    }
    for (let x = 0; x < N; ++x) {
        const r = rule(x), old = c.old(x);
        const got = outputs(c, x, r), wanted = outputs(c, x, old);
        compare("rule", x, r, minimum[x]);
        compare("tier", x, div(r, 128), div(c.start, 128));
        compare("in_band", x, c.start <= r && r < c.start + c.period, true);
        for (let i = 0; i < c.list.length; ++i)
            compare(c.list[i], x, got[i], wanted[i]);
        if (x < 64) compare("risk", x, got[c.list.length], wanted[c.list.length]);
    }
    for (let x = 0; x < N; ++x)
        compare(c.late, x + N, extra(c, x, rule(x)), extra(c, x, c.old(x)));

    const clients = [...c.list, "risk"].filter(k => errors[k]);
    const one = div(c.old(0), 128) === 0 && div(rule(0), 128) === div(c.start, 128);
    const short = one && clients.every(k => k === c.late && errors[k].first.x >= N);
    const extended = one && !clients.length;
    const tier = extended && !errors.tier;
    const bounded = extended && !errors.in_band;
    const oracle = tier && !errors.rule;
    check(bounded === oracle, "cross-check " + source);
    return {source, pass: {short, extended, tier, bounded, oracle}, errors};
}

function study(c) {
    prepare(c);
    const {minimum, stats} = search(c);
    const results = {};
    for (const [name, source] of Object.entries(examples(c))) {
        const row = evaluate(c, minimum, source);
        check(row.pass.oracle === (name === "minimum"), name);
        results[name] = row;
    }
    check(!results.draft.pass.short, "known draft");
    const last = results.nonminimal;
    check(last.pass.tier && last.errors.rule.count === 1 &&
          last.errors.rule.first.x === N - 1, "last code");
    check(results.wrong_class.pass.extended && !results.wrong_class.pass.tier, "last class");
    check(results.shifted_low.pass.extended && !results.shifted_low.pass.tier, "lower bound");
    check(results.shifted_high.pass.tier, "upper bound");
    for (const [name, keys] of [
        ["visible_only", [c.visible]], ["deep_only", [c.deep]], ["late_only", [c.late]],
        ["late_and_deep", [c.late, c.deep]]
    ]) {
        const row = results[name];
        check(Object.keys(row.errors).length === keys.length + 1 && row.errors.rule.count === 1, name);
        for (const k of keys) {
            const err = row.errors[k];
            check(err.count === 1 && err.first.x === (k === c.late ? 8191 : 4095), k);
        }
        check(row.pass.short === (name === "late_only") && !row.pass.extended, "short");
    }
    return {module: c.name, start: c.start, period: c.period, stats, examples: results};
}

console.log(JSON.stringify(configs.map(study), null, 2));
