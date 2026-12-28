const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { spawnSync } = require("node:child_process");
const vm = require("node:vm");

const root = path.resolve(__dirname, "..");
const context = { window: { KX: {} } };
vm.createContext(context);
for (const file of ["languages.js", "synth.js", "generate.js"]) {
  vm.runInContext(fs.readFileSync(path.join(root, "docs", "js", file), "utf8"), context, { filename: file });
}
const K = context.window.KX;

function commandExists(command) {
  const result = spawnSync(command, ["--version"], { encoding: "utf8", timeout: 10000 });
  return !result.error;
}
function run(command, args, options = {}) {
  const result = spawnSync(command, args, {
    cwd: options.cwd,
    encoding: "utf8",
    input: options.input,
    timeout: 30000
  });
  if (result.error) throw result.error;
  assert.equal(result.status, 0,
    command + " failed (exit " + result.status + "):\\n" + (result.stderr || "") + "\\n" + (result.stdout || ""));
  return result.stdout.trim();
}
function generated(language) {
  const result = K.generate.run("fibonacci sequence 5", language);
  assert.equal(result.supported, true, language);
  assert.ok(result.code && result.code.trim(), language + " produced empty code");
  return result.code;
}
function assertFibonacci(stdout, language) {
  const values = stdout.match(/-?\\d+/g) || [];
  assert.deepEqual(values.slice(-5), ["0", "1", "1", "2", "3"], language + " runtime output");
}

test("generated C compiles with warnings enabled and runs correctly", (t) => {
  if (!commandExists("gcc")) return t.skip("gcc is not installed locally");
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "kodrixa-c-"));
  try {
    const source = path.join(dir, "main.c");
    fs.writeFileSync(source, generated("c"));
    run("gcc", ["-std=c11", "-Wall", "-Wextra", "-Werror", "-pedantic", source, "-lm", "-o", path.join(dir, "app")]);
    assertFibonacci(run(path.join(dir, "app"), []), "C");
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

test("generated C++ compiles with warnings enabled and runs correctly", (t) => {
  if (!commandExists("g++")) return t.skip("g++ is not installed locally");
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "kodrixa-cpp-"));
  try {
    const source = path.join(dir, "main.cpp");
    fs.writeFileSync(source, generated("cpp"));
    run("g++", ["-std=c++17", "-Wall", "-Wextra", "-Werror", "-pedantic", source, "-o", path.join(dir, "app")]);
    assertFibonacci(run(path.join(dir, "app"), []), "C++");
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

test("generated C# compiles and runs correctly", (t) => {
  if (!commandExists("mcs") || !commandExists("mono")) return t.skip("Mono C# compiler/runtime is not installed locally");
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "kodrixa-csharp-"));
  try {
    const source = path.join(dir, "Program.cs");
    fs.writeFileSync(source, generated("csharp"));
    run("mcs", ["-warnaserror+", "-out:" + path.join(dir, "app.exe"), source]);
    assertFibonacci(run("mono", [path.join(dir, "app.exe")]), "C#");
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

test("generated Java compiles and runs correctly", (t) => {
  if (!commandExists("javac") || !commandExists("java")) return t.skip("JDK is not installed locally");
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "kodrixa-java-"));
  try {
    fs.writeFileSync(path.join(dir, "Main.java"), generated("java"));
    run("javac", ["-Xlint:all", path.join(dir, "Main.java")], { cwd: dir });
    assertFibonacci(run("java", ["-cp", dir, "Main"], { cwd: dir }), "Java");
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

test("generated JavaScript runs correctly", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "kodrixa-js-"));
  try {
    const source = path.join(dir, "main.js");
    fs.writeFileSync(source, generated("javascript"));
    assertFibonacci(run("node", [source]), "JavaScript");
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

test("generated Go compiles and runs correctly", (t) => {
  if (!commandExists("go")) return t.skip("Go is not installed locally");
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "kodrixa-go-"));
  try {
    const source = path.join(dir, "main.go");
    fs.writeFileSync(source, generated("go"));
    run("gofmt", ["-w", source]);
    assertFibonacci(run("go", ["run", source], { cwd: dir }), "Go");
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

test("generated Rust compiles and runs correctly", (t) => {
  if (!commandExists("rustc")) return t.skip("Rust is not installed locally");
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "kodrixa-rust-"));
  try {
    const source = path.join(dir, "main.rs");
    fs.writeFileSync(source, generated("rust"));
    run("rustc", ["--edition=2021", source, "-o", path.join(dir, "app")]);
    assertFibonacci(run(path.join(dir, "app"), []), "Rust");
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

test("generated Python runs correctly", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "kodrixa-python-"));
  try {
    const source = path.join(dir, "main.py");
    fs.writeFileSync(source, generated("python"));
    assertFibonacci(run("python", [source]), "Python");
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

test("generated PHP runs correctly", (t) => {
  if (!commandExists("php")) return t.skip("PHP is not installed locally");
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "kodrixa-php-"));
  try {
    const source = path.join(dir, "main.php");
    fs.writeFileSync(source, generated("php"));
    run("php", ["-l", source]);
    assertFibonacci(run("php", [source]), "PHP");
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

test("generated Ruby runs correctly", (t) => {
  if (!commandExists("ruby")) return t.skip("Ruby is not installed locally");
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "kodrixa-ruby-"));
  try {
    const source = path.join(dir, "main.rb");
    fs.writeFileSync(source, generated("ruby"));
    run("ruby", ["-c", source]);
    assertFibonacci(run("ruby", [source]), "Ruby");
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

test("generated SQL executes in SQLite and returns rows", (t) => {
  if (!commandExists("sqlite3")) return t.skip("sqlite3 CLI is not installed locally");
  const result = K.generate.run("Create a table of students and query their scores", "sql");
  assert.equal(result.supported, true);
  const output = run("sqlite3", ["-batch", "-noheader", ":memory:"], { input: result.code });
  assert.match(output, /alpha|beta|gamma/i);
  assert.match(output, /3/);
});
