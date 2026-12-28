#!/usr/bin/env python3
"""Opt-in live-AI compile/run smoke tests for KODRIXA's 15 additional languages.

Set KODRIXA_API_KEY and install the matching toolchains, then run:
    python tests/live_ai_language_smoke.py

For each language this requests a standalone Fibonacci program from the configured
provider, writes it to a temporary directory, then invokes that language's compiler
or interpreter. Missing toolchains are reported as SKIP, not as passing tests.
"""
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap

ROOT = pathlib.Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
EXPECTED = ["0", "1", "1", "2", "3"]
_DB_TEMP = None

# Each entry describes a native compiler/interpreter. MATLAB uses Octave's
# MATLAB-compatible subset; Objective-C uses GCC's Objective-C frontend.
TARGETS = {
    "dart": ("main.dart", ["dart", "run", "{src}"], "Dart 3"),
    "scala": ("Main.scala", ["scalac", "-d", "{work}/classes", "{src}"], "Scala 2.11+"),
    "r": ("main.R", ["Rscript", "{src}"], "Base R"),
    "lua": ("main.lua", ["lua", "{src}"], "Lua 5.4"),
    "perl": ("main.pl", ["perl", "{src}"], "Perl"),
    "bash": ("main.sh", ["bash", "{src}"], "Bash"),
    "powershell": ("main.ps1", ["pwsh", "-NoLogo", "-NoProfile", "-File", "{src}"], "PowerShell 7"),
    "elixir": ("main.exs", ["elixir", "{src}"], "Elixir"),
    "haskell": ("Main.hs", ["runghc", "{src}"], "GHC"),
    "julia": ("main.jl", ["julia", "--startup-file=no", "{src}"], "Julia"),
    "matlab": ("main.m", ["octave", "--quiet", "--no-gui", "{src}"], "GNU Octave / MATLAB-compatible syntax"),
    "objectivec": ("main.m", ["gcc", "-x", "objective-c", "-Wall", "-Wextra", "{src}", "-o", "{work}/app"], "GNU Objective-C"),
    "fsharp": ("main.fsx", ["dotnet", "fsi", "--exec", "{src}"], ".NET F# Interactive"),
    "vbnet": ("Program.vb", [], ".NET VB.NET"),
    "groovy": ("main.groovy", ["groovy", "{src}"], "Groovy"),
}

PROMPTS = {
    "dart": "Dart 3 with sound null safety and a void main() entry point.",
    "scala": "Scala 2.11-compatible code in object Main with def main(args: Array[String]): Unit.",
    "r": "Base R only, print each value on its own line using cat() or writeLines().",
    "lua": "Lua 5.4; use local variables and a numeric for loop.",
    "perl": "Modern Perl with use strict and use warnings; use lexical variables.",
    "bash": "A Bash 4+ script with a shebang and safely quoted variables.",
    "powershell": "PowerShell 7 script using Write-Output.",
    "elixir": "A standalone Elixir .exs script with immutable values.",
    "haskell": "Haskell 2010, module Main, main :: IO (), use putStrLn.",
    "julia": "A standalone Julia 1.x script using println.",
    "matlab": "A MATLAB-compatible script without toolboxes or local functions. It will run on GNU Octave, so use common MATLAB syntax and fprintf.",
    "objectivec": "Objective-C source with #import <stdio.h> and int main(void). Avoid Foundation; use puts or printf.",
    "fsharp": "An F# script compatible with .NET 10 F# Interactive; use printfn.",
    "vbnet": "A VB.NET console program compatible with .NET 10, Module Program, Sub Main, Option Strict On, Console.WriteLine.",
    "groovy": "A standalone Groovy script; use println and ordinary mutable variables.",
}


def run(command, cwd=None, timeout=120):
    # Generated code is untrusted. Do not pass API keys, CI tokens or other
    # repository secrets to compilers/interpreters executing model output.
    allowed_env = (
        "PATH", "HOME", "TMPDIR", "TEMP", "TMP", "LANG", "LC_ALL",
        "JAVA_HOME", "DOTNET_ROOT", "DOTNET_CLI_HOME", "NUGET_PACKAGES",
        "GOROOT", "GOPATH", "JULIA_DEPOT_PATH",
    )
    safe_env = {key: os.environ[key] for key in allowed_env if key in os.environ}
    if cwd:
        isolated_home = pathlib.Path(cwd) / ".kodrixa-home"
        isolated_tmp = pathlib.Path(cwd) / ".kodrixa-tmp"
        isolated_home.mkdir(exist_ok=True)
        isolated_tmp.mkdir(exist_ok=True)
        safe_env["HOME"] = str(isolated_home)
        safe_env["TMPDIR"] = str(isolated_tmp)
        safe_env["TEMP"] = str(isolated_tmp)
        safe_env["TMP"] = str(isolated_tmp)
        safe_env["DOTNET_CLI_HOME"] = str(isolated_home)
        safe_env["NUGET_PACKAGES"] = str(isolated_tmp / "nuget")
    result = subprocess.run(command, cwd=str(cwd) if cwd else None, env=safe_env,
                            text=True, capture_output=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError("Command failed: " + " ".join(command) + "\n" +
                           result.stdout[-2000:] + "\n" + result.stderr[-3000:])
    return result.stdout + "\n" + result.stderr


def generate(language):
    global _DB_TEMP
    if not os.environ.get("KODRIXA_API_KEY", "").strip():
        raise RuntimeError("KODRIXA_API_KEY is not configured")
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))
    if _DB_TEMP is None:
        _DB_TEMP = tempfile.TemporaryDirectory(prefix="kodrixa-live-db-")
        # The imported server owns this temporary DB path for the test process.
        os.environ["KODRIXA_DB_PATH"] = str(pathlib.Path(_DB_TEMP.name) / "auth.sqlite3")
    import server
    prompt = (
        PROMPTS[language] + " Write a complete standalone Fibonacci program. "
        "When executed, print exactly five lines: 0, 1, 1, 2, 3, in that order. "
        "Use no external packages, network, files or interactive input. "
        "Return source code only, with a valid entry point."
    )
    raw = server.call_provider("generate", {
        "language": language,
        "description": prompt,
    })
    return server.normalize("generate", raw)["code"].strip()


def output_numbers(text):
    return [line.strip() for line in text.splitlines()
            if re.fullmatch(r"[0-3]", line.strip())]


def main():
    if not os.environ.get("KODRIXA_API_KEY", "").strip():
        print("ERROR: set KODRIXA_API_KEY before running this optional test.", file=sys.stderr)
        return 2

    passed, skipped, failed = [], [], []
    for language, (filename, command, toolchain) in TARGETS.items():
        # Scala also needs scalac; Objective-C compilation is performed before run.
        required = {"scala": ("scala", "scalac"), "objectivec": ("gcc",),
                    "vbnet": ("dotnet",)}.get(language, (command[0] if command else "dotnet",))
        missing = [name for name in required if shutil.which(name) is None]
        if missing:
            skipped.append(language + ": missing " + ", ".join(missing))
            print("SKIP", language, "-", skipped[-1])
            continue
        try:
            code = generate(language)
            if not code or "```" in code:
                raise RuntimeError("provider did not return plain, non-empty source code")
            with tempfile.TemporaryDirectory(prefix="kodrixa-" + language + "-") as tmp:
                work = pathlib.Path(tmp)
                (work / "classes").mkdir()
                source = work / filename
                source.write_text(code + "\n", encoding="utf-8")

                if language == "vbnet":
                    project = work / "vb"
                    project.mkdir()
                    (project / "Program.vb").write_text(code + "\n", encoding="utf-8")
                    (project / "Program.vbproj").write_text(textwrap.dedent("""\
                        <Project Sdk="Microsoft.NET.Sdk">
                          <PropertyGroup>
                            <OutputType>Exe</OutputType>
                            <TargetFramework>net10.0</TargetFramework>
                            <OptionStrict>On</OptionStrict>
                          </PropertyGroup>
                        </Project>
                    """), encoding="utf-8")
                    output = run(["dotnet", "run", "--project", str(project),
                                  "--configuration", "Release", "--verbosity", "quiet"], cwd=work)
                elif language == "scala":
                    compile_cmd = [part.replace("{src}", str(source)).replace("{work}", str(work))
                                   for part in command]
                    run(compile_cmd, cwd=work)
                    output = run(["scala", "-cp", str(work / "classes"), "Main"], cwd=work)
                elif language == "objectivec":
                    binary = work / "app"
                    run(["gcc", "-x", "objective-c", "-Wall", "-Wextra",
                         str(source), "-o", str(binary)], cwd=work)
                    output = run([str(binary)], cwd=work)
                else:
                    cmd = [part.replace("{src}", str(source)).replace("{work}", str(work))
                           for part in command]
                    output = run(cmd, cwd=work)

                actual = output_numbers(output)
                if actual[-5:] != EXPECTED:
                    raise RuntimeError("wrong runtime output; expected %r, got %r\n%s" %
                                       (EXPECTED, actual, output[-2000:]))
            passed.append(language)
            print("PASS", language, "-", toolchain, "generated and executed")
        except Exception as exc:
            failed.append((language, str(exc)))
            print("FAIL", language, "-", str(exc).splitlines()[0])

    print("\nLive AI compiler matrix: %d passed, %d skipped, %d failed" %
          (len(passed), len(skipped), len(failed)))
    for language, reason in failed:
        print("FAIL", language, reason)
    return 1 if failed else (2 if skipped else 0)


if __name__ == "__main__":
    raise SystemExit(main())