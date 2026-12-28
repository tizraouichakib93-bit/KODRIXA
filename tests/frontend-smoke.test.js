const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const root = path.resolve(__dirname, "..");
const context = { window: { KX: {} } };
vm.createContext(context);

for (const file of ["languages.js", "synth.js", "generate.js"]) {
  const source = fs.readFileSync(path.join(root, "docs", "js", file), "utf8");
  vm.runInContext(source, context, { filename: file });
}

const K = context.window.KX;

test("the registry exposes all 15 advertised languages", () => {
  assert.equal(K.languages.LANGS.length, 15);
  assert.equal(new Set(K.languages.ids).size, 15);
});

test("the local generator returns non-empty output for every registered language", () => {
  for (const language of K.languages.ids) {
    const result = K.generate.run("count to 5", language);
    assert.equal(result.supported, true, language + " should support the curated count pattern");
    assert.ok(typeof result.code === "string" && result.code.trim().length > 0,
      language + " returned an empty program");
    if (language === "sql") {
      assert.match(result.code, /CREATE TABLE/i);
      assert.match(result.code, /SELECT/i);
    } else if (language === "html") {
      assert.match(result.code, /<!DOCTYPE html>/i);
      assert.match(result.code, /<main|<article|<section/i);
    } else if (language === "ruby") {
      assert.match(result.code, /\.upto\(/, "ruby should use its idiomatic numeric iteration");
    } else {
      assert.match(result.code, /\bfor\b/, language + " should contain the counting loop");
    }
  }
});

test("mutable Fibonacci state is reassigned rather than redeclared as constants", () => {
  const result = K.generate.run("fibonacci sequence 5", "javascript");
  assert.equal(result.supported, true);
  assert.match(result.code, /let a = 0/);
  assert.match(result.code, /a = b/);
  assert.doesNotMatch(result.code, /const a = 0/);

  const printed = [];
  const sandbox = { console: { log: (...values) => printed.push(values[0]) } };
  new vm.Script(result.code, { filename: "generated-fibonacci.js" }).runInNewContext(sandbox);
  assert.deepEqual(printed, [0, 1, 1, 2, 3]);
});

test("unsupported free-form requests are rejected instead of shown as complete code", () => {
  const result = K.generate.run(
    "Build a complete social network with messaging, payments and analytics",
    "python"
  );
  assert.equal(result.supported, false);
  assert.equal(result.code, "");
});
