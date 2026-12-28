const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const root = path.resolve(__dirname, "..");
const context = { window: { KX: {} } };
vm.createContext(context);

for (const file of ["languages.js", "synth.js", "generate.js", "translate.js"]) {
  const source = fs.readFileSync(path.join(root, "docs", "js", file), "utf8");
  vm.runInContext(source, context, { filename: file });
}

const K = context.window.KX;

test("the registry exposes all 30 advertised languages", () => {
  assert.equal(K.languages.LANGS.length, 30);
  assert.equal(new Set(K.languages.ids).size, 30);
});

test("the local generator is enabled only for languages with verified emitters", () => {
  for (const language of K.languages.ids) {
    const result = K.generate.run("count to 5", language);
    if (K.languages.get(language).aiOnly) {
      assert.equal(result.supported, false, language + " must require live AI until a local emitter is verified");
      assert.equal(result.code, "");
      continue;
    }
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

test("local translator refuses to fake output for all 15 live-AI-only languages", () => {
  const additions = [
    "dart", "scala", "r", "lua", "perl", "bash", "powershell", "elixir",
    "haskell", "julia", "matlab", "objectivec", "fsharp", "vbnet", "groovy"
  ];
  for (const language of additions) {
    const forward = K.translate.translate("print(1)", "python", language);
    assert.equal(forward.supported, false, language + " must require live AI");
    assert.equal(forward.code, "");
    assert.match(forward.limitations.join(" "), /requires the live AI backend/i);
    const reverse = K.translate.translate("print(1)", language, "python");
    assert.equal(reverse.supported, false, language + " source must require live AI");
    assert.equal(reverse.code, "");
  }
});

test("all AI-only languages are registered as live-backend capabilities", () => {
  const expected = [
    "dart", "scala", "r", "lua", "perl", "bash", "powershell", "elixir",
    "haskell", "julia", "matlab", "objectivec", "fsharp", "vbnet", "groovy"
  ];
  for (const language of expected) {
    const metadata = K.languages.get(language);
    assert.equal(metadata.aiOnly, true, language);
    assert.equal(metadata.cap.gen, "full", language);
    assert.equal(metadata.cap.translate, "full", language);
  }
});

test("mutable Fibonacci variables use mutable declarations in every imperative language", () => {
  const declarations = {
    c: /int a = 0;/,
    cpp: /int a = 0;/,
    csharp: /int a = 0;/,
    java: /int a = 0;/,
    javascript: /let a = 0/,
    typescript: /let a: number = 0/,
    go: /a := 0/,
    rust: /let mut a = 0/,
    swift: /var a = 0/,
    kotlin: /var a = 0/,
    php: /\$a = 0;/,
    python: /a = 0/,
    ruby: /a = 0/
  };
  for (const [language, declaration] of Object.entries(declarations)) {
    const result = K.generate.run("fibonacci sequence 5", language);
    assert.equal(result.supported, true, language);
    assert.match(result.code, declaration, language + " should declare mutable state correctly");
    const assignment = language === "php"
      ? /\$a\s*=\s*\$b\s*;/
      : /(^|\n)\s*a\s*=\s*b\s*;?\s*(?=\n|$)/m;
    assert.match(result.code, assignment, language + " should reassign the existing variable");
    if (language === "javascript" || language === "typescript") {
      assert.doesNotMatch(result.code, /const a = 0/);
    } else if (language === "swift" || language === "kotlin") {
      assert.doesNotMatch(result.code, /val a = 0|let a = 0/);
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

test("provider-supplied output tab IDs are restricted before DOM attribute insertion", () => {
  const app = fs.readFileSync(path.join(root, "docs", "app.js"), "utf8");
  assert.ok(app.includes("return /^[A-Za-z][A-Za-z0-9_-]{0,63}$/.test(token)"));
});

test("shared UI status renderers use text-safe DOM construction", () => {
  const ui = fs.readFileSync(path.join(root, "docs", "js", "ui.js"), "utf8");
  for (const name of ["mountModeNote", "showLoading", "showError", "showEmpty"]) {
    const start = ui.indexOf("function " + name + "(");
    assert.notEqual(start, -1, name + " exists");
    const next = ui.indexOf("\n  function ", start + 10);
    const body = ui.slice(start, next === -1 ? ui.length : next);
    assert.doesNotMatch(body, /innerHTML|outerHTML/, name + " must not parse dynamic HTML");
    assert.match(body, /replaceChildren/, name + " should construct nodes safely");
  }
});

test("SVG icon tokens are validated before being inserted into markup", () => {
  const app = fs.readFileSync(path.join(root, "docs", "app.js"), "utf8");
  assert.match(app, /function icon\(name, className = 'icon'\)/);
  assert.ok(app.includes("const safeName = /^[a-z][a-z0-9-]{0,39}$/i.test(String(name || ''))"));
  assert.ok(app.includes("const safeClass = /^[a-z][a-z0-9 _-]{0,39}$/i.test(String(className || ''))"));
});
