/* Executes generated programs and checks their answers, not just that they run. */
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { spawnSync } = require("node:child_process");
const vm = require("node:vm");

const context = { window: { KX: {} } };
vm.createContext(context);
for (const file of ["languages.js", "synth.js", "generate.js"]) {
  vm.runInContext(fs.readFileSync(path.resolve(__dirname, "..", "docs", "js", file), "utf8"), context, { filename: file });
}
const K = context.window.KX;

const has = (command, flag = "--version") => !spawnSync(command, [flag], { timeout: 10000 }).error;
const exec = (command, args, cwd, input) => {
  const r = spawnSync(command, args, { cwd, input, encoding: "utf8", timeout: 60000 });
  assert.equal(r.status, 0, command + ": " + r.stderr);
  return r.stdout;
};
const RUNNERS = {
  python: { ok: has("python3"), file: "main.py", run: (d, f, i) => exec("python3", [f], d, i) },
  javascript: { ok: true, file: "main.js", run: (d, f, i) => exec("node", [f], d, i) },
  c: { ok: has("gcc"), file: "main.c", run: (d, f, i) => { exec("gcc", ["-std=c11", f, "-o", "app", "-lm"], d); return exec(path.join(d, "app"), [], d, i); } },
  cpp: { ok: has("g++"), file: "main.cpp", run: (d, f, i) => { exec("g++", ["-std=c++17", f, "-o", "app"], d); return exec(path.join(d, "app"), [], d, i); } },
  java: { ok: has("javac"), file: "Main.java", run: (d, f, i) => { exec("javac", [f], d); return exec("java", ["-cp", d, "Main"], d, i); } },
  csharp: { ok: has("mcs") && has("mono"), file: "Program.cs", run: (d, f, i) => { exec("mcs", ["-out:app.exe", f], d); return exec("mono", ["app.exe"], d, i); } },
  ruby: { ok: has("ruby"), file: "main.rb", run: (d, f, i) => exec("ruby", [f], d, i) },
  rust: { ok: has("rustc"), file: "main.rs", run: (d, f, i) => { exec("rustc", ["--edition=2021", f, "-o", "app"], d); return exec(path.join(d, "app"), [], d, i); } },
  go: { ok: has("go", "version"), file: "main.go", run: (d, f, i) => exec("go", ["run", f], d, i) },
  php: { ok: has("php"), file: "main.php", run: (d, f, i) => exec("php", [f], d, i) }
};

const range = (a, b) => Array.from({ length: Math.abs(b - a) + 1 }, (_, i) => a + (b > a ? i : -i));
const numbers = (out) => (out.match(/\d+/g) || []).map(Number);
const CASES = [
  ["sum of numbers from 1 to 100", (o) => assert.match(o, /Sum:\s*5050/)],
  ["sum of 5 and 7", (o) => assert.match(o, /Sum:\s*12\b/)],
  ["factorial of 12", (o) => assert.match(o, /479001600/)],
  ["factorial of 0", (o) => assert.match(o, /0! =\s*1\b/)],
  ["check if 17 is prime", (o) => assert.match(o, /17 is prime/)],
  ["check if 21 is prime", (o) => assert.match(o, /21 is not prime/)],
  ["check if 1 is prime", (o) => assert.match(o, /1 is not prime/)],
  ["primes up to 20", (o) => assert.deepEqual(numbers(o), [2, 3, 5, 7, 11, 13, 17, 19])],
  ["countdown from 10", (o) => assert.deepEqual(numbers(o), range(10, 1))],
  ["countdown from 10 to 5", (o) => assert.deepEqual(numbers(o), range(10, 5))],
  ["count from 5 to 10", (o) => assert.deepEqual(numbers(o), range(5, 10))],
  ["count to 300", (o) => assert.deepEqual(numbers(o), range(1, 300))]
];

for (const [language, runner] of Object.entries(RUNNERS)) {
  test("generated " + language + " gives correct answers", { skip: !runner.ok && "toolchain not installed" }, () => {
    for (const [request, check] of CASES) {
      const result = K.generate.run(request, language);
      assert.equal(result.supported, true, request);
      const dir = fs.mkdtempSync(path.join(os.tmpdir(), "kodrixa-acc-"));
      try {
        fs.writeFileSync(path.join(dir, runner.file), result.code);
        try { check(runner.run(dir, runner.file)); }
        catch (error) { error.message = request + " (" + language + "): " + error.message; throw error; }
      } finally { fs.rmSync(dir, { recursive: true, force: true }); }
    }
  });
}

test("requests the local engine cannot answer are refused, not guessed", () => {
  const cases = [
    ["reverse the string hello", "python"], ["calculator", "python"], ["build a factory class", "python"],
    ["factorial of 25", "c"], ["factorial of 25", "java"], ["fibonacci sequence 60", "c"],
    ["average of 1.5 2.5", "c"], ["count to 100000", "python"],
    ["check if level is a palindrome", "python"]
  ];
  for (const [request, language] of cases) {
    const result = K.generate.run(request, language);
    assert.equal(result.supported, false, request + " (" + language + ")");
    assert.equal(result.code, "");
  }
  assert.match(K.generate.run("factorial of 25", "python").code, /range\(2, 26\)/);
});

/* Every local pattern must build and run, not only the Fibonacci one. */
const PATTERNS = [
  "count to 5", "countdown from 5", "fibonacci sequence 8", "recursive fibonacci 8", "factorial of 6",
  "recursive factorial of 6", "primes up to 20", "check if 17 is prime", "is 12321 a palindrome",
  "reverse the list 1 2 3", "sort the numbers 5 3 9 1", "average of 4 8 15", "filter even numbers 1 2 3 4",
  "multiplication table 3", "guessing game", "convert 100 celsius to fahrenheit", "say hello",
  "bmi calculator", "todo list", "loop over a list of numbers", "show a random item from a list",
  "ask the user for input and print the list", "print \"Bonjour\"", "count to 3 as a function"
];
const INPUT = range(1, 200).join("\n") + "\n";
const PROMPT_SHIM = "const lines=require('fs').readFileSync(0,'utf8').split('\\n');global.prompt=()=>lines.shift();\n";

for (const [language, runner] of Object.entries(RUNNERS)) {
  test("every local pattern builds and runs in " + language, { skip: !runner.ok && "toolchain not installed" }, () => {
    for (const request of PATTERNS) {
      const result = K.generate.run(request, language);
      if (!result.supported) continue;
      const dir = fs.mkdtempSync(path.join(os.tmpdir(), "kodrixa-all-"));
      try {
        fs.writeFileSync(path.join(dir, runner.file), language === "javascript" ? PROMPT_SHIM + result.code : result.code);
        try { runner.run(dir, runner.file, INPUT); }
        catch (error) { error.message = request + " (" + language + "): " + error.message; throw error; }
      } finally { fs.rmSync(dir, { recursive: true, force: true }); }
    }
  });
}

