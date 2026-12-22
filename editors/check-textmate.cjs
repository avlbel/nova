// Optional integration check. Run from a checkout with the dependencies in the editor README.
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const tm = require("vscode-textmate");
const onig = require("vscode-oniguruma");

async function check() {
  const wasm = readFileSync(require.resolve("vscode-oniguruma/release/onig.wasm"));
  await onig.loadWASM(wasm.buffer.slice(wasm.byteOffset, wasm.byteOffset + wasm.byteLength));
  const filename = path.join(__dirname, "vscode/syntaxes/nova.tmLanguage.json");
  const registry = new tm.Registry({
    onigLib: Promise.resolve({
      createOnigScanner: patterns => new onig.OnigScanner(patterns),
      createOnigString: text => new onig.OnigString(text),
    }),
    loadGrammar: async scope => scope === "source.nova"
      ? tm.parseRawGrammar(readFileSync(filename, "utf8"), filename) : null,
  });
  const grammar = await registry.loadGrammar("source.nova");
  function expect(line, word, scope) {
    const pos = line.indexOf(word);
    assert.ok(pos >= 0);
    const token = grammar.tokenizeLine(line, tm.INITIAL).tokens.find(
      t => t.startIndex <= pos && t.endIndex >= pos + word.length
    );
    assert.equal(token?.scopes.at(-1), scope, line);
  }
  expect("fn  total(x: &Array<usize>) -> usize {", "total", "entity.name.function.nova");
  expect("entity Job {", "Job", "entity.name.type.nova");
  expect("if x != none && true {", "&&", "keyword.operator.nova");
  expect("let fn_2 = 42", "fn_2", "source.nova");
  expect('let s = "a//b" // if true', "//b", "string.quoted.double.nova");
  expect('let s = "a//b" // if true', "if true", "comment.line.double-slash.nova");
  expect('let s = "a\\"b"', '\\"', "constant.character.escape.nova");
  expect('let s = "a\\"b"', "b", "string.quoted.double.nova");
  const broken = grammar.tokenizeLine('let s = "open', tm.INITIAL);
  assert.equal(grammar.tokenizeLine("return 1", broken.ruleStack).tokens[0].scopes.at(-1),
               "keyword.control.nova");

  const root = path.dirname(__dirname);
  const files = execFileSync("git", ["ls-files", "-z", "--", "*.nova"], {
    cwd: root, encoding: "utf8",
  }).split("\0").filter(Boolean);
  let count = 0;
  for (const file of files) {
    const text = readFileSync(path.join(root, file), "utf8");
    assert.doesNotMatch(text, /^\s*fn[ \t]+@/m, file);
    let state = tm.INITIAL;
    for (const line of text.split(/\r\n?|\n/)) {
      const row = grammar.tokenizeLine(line, state);
      assert.equal(row.stoppedEarly, false, file);
      assert.equal(row.ruleStack.depth, 1, file + " " + line);
      state = row.ruleStack;
    }
    count++;
  }
  assert.ok(count > 0);
  console.log(count, "Nova source files checked");
  registry.dispose();
}

check().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
