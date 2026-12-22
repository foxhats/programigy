#!/usr/bin/env python3
"""Checks content packs before the game uses them.

    python3 validate.py                              every pack
    python3 validate.py my_content/codechecks/x.json just one
    python3 validate.py --quick                      skip compiling CodeChecks

For CodeChecks it also fills in every accepted answer and asks a real compiler
whether the result is valid, when that compiler is installed. The code is only
checked, never run.
"""

import argparse
import concurrent.futures
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from programigy import packs

CPP_HEADERS = ["algorithm", "array", "cmath", "cstdint", "fstream", "functional", "iostream", "map",
               "memory", "numeric", "optional", "set", "sstream", "stdexcept", "string", "thread",
               "unordered_map", "utility", "variant", "vector"]
TIMEOUT = 60


def indent(text, tabs=1):
    return "\n".join("\t" * tabs + row if row.strip() else row for row in text.split("\n"))


def as_cpp(check, code):
    if check["scope"] == "file":
        return f"{check['setup']}\n{code}\n"
    return f"int main() {{\n{check['setup']}\n{code}\n}}\n"


def prepare_cpp(folder):
    """Compiles the standard headers once, so each check doesn't have to."""
    header = Path(folder, "common.hpp")
    header.write_text("".join(f"#include <{h}>\n" for h in CPP_HEADERS) + "using namespace std;\n")
    subprocess.run(["g++", "-std=c++20", "-w", "-x", "c++-header", str(header), "-o", f"{header}.gch"],
                   capture_output=True, timeout=TIMEOUT)


def as_gdscript(check, code):
    if check["scope"] == "file":
        whole = f"{check['setup']}\n{code}\n"
        return whole if "extends " in whole else f"extends Node\n{whole}"
    body = "\n".join(filter(None, [check["setup"], code]))
    return f"extends Node\nfunc _check():\n{indent(body)}\n"


def as_lua(check, code):
    return f"{check['setup']}\n{code}\n"


def lua_library():
    """The Lua library many Linux desktops already have, for when luac isn't installed."""
    try:
        lua = ctypes.CDLL("liblua5.4.so.0")
        lua.luaL_newstate.restype = ctypes.c_void_p
        lua.lua_close.argtypes = [ctypes.c_void_p]
        lua.luaL_loadbufferx.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t,
                                         ctypes.c_char_p, ctypes.c_char_p]
        lua.lua_tolstring.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        lua.lua_tolstring.restype = ctypes.c_char_p
        return lua
    except (OSError, AttributeError):
        return None


def check_lua(lua, code):
    """Compiles text (never bytecode) without running it. Returns an error or None."""
    state, data = lua.luaL_newstate(), code.encode()
    try:
        if lua.luaL_loadbufferx(state, data, len(data), b"=code", b"t") == 0:
            return None
        return (lua.lua_tolstring(state, -1, None) or b"not valid code").decode(errors="replace")
    finally:
        lua.lua_close(state)


def compilers():
    """syntax -> (file ending, code builder, command or Lua library)"""
    found = {}
    if shutil.which("g++"):
        found["cpp"] = (".cpp", as_cpp, ["g++", "-std=c++20", "-fsyntax-only", "-w", "-include", "common.hpp"])
    godot = shutil.which("godot") or shutil.which("godot4")
    if godot:
        found["gdscript"] = (".gd", as_gdscript, [godot, "--headless", "--check-only", "--script"])
    luac = next(filter(None, map(shutil.which, ("luac5.4", "luac", "luac5.3", "luac5.1"))), None)
    if luac:
        found["lua"] = (".lua", as_lua, [luac, "-p"])
    elif lua := lua_library():
        found["lua"] = (".lua", as_lua, lua)
    return found


def compile_answer(job):
    """Returns an error line, or None if the filled-in code is valid."""
    folder, name, ending, code, command = job
    if not isinstance(command, list):
        return check_lua(command, code)
    path = Path(folder) / f"{name}{ending}"
    path.write_text(code, encoding="utf-8")
    try:
        done = subprocess.run([*command, str(path)], cwd=folder, capture_output=True, text=True,
                              errors="replace", timeout=TIMEOUT, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return f"checking took longer than {TIMEOUT} seconds"
    if done.returncode == 0:
        return None
    rows = [r.strip() for r in (done.stderr + done.stdout).splitlines() if "rror" in r]
    return (rows[0] if rows else "not valid code").replace(str(path), "code")


def check_syntax(checks, syntax, tool):
    ending, build, command = tool
    with tempfile.TemporaryDirectory(prefix="programigy-") as folder:
        # a real file for snippets that load one
        Path(folder, "player.gd").write_text("extends Node\n", encoding="utf-8")
        if syntax == "cpp":
            prepare_cpp(folder)
        jobs, labels = [], []
        for n, check in enumerate(checks):
            for a, answer in enumerate(check["answers"]):
                code = check["code"].replace(packs.BLANK, answer)
                jobs.append((folder, f"check_{n}_{a}", ending, build(check, code), command))
                labels.append((check["id"], answer))
        workers = max(1, min(8, (os.cpu_count() or 2) - 1))
        with concurrent.futures.ThreadPoolExecutor(workers) as pool:
            results = list(pool.map(compile_answer, jobs))
    return [f"{check_id}: with \"{answer}\" filled in, {syntax} says: {error}. If the snippet needs "
            "hidden code around it, use \"setup\" or \"scope\": \"file\""
            for (check_id, answer), error in zip(labels, results) if error]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--quick", action="store_true", help="skip compiling CodeChecks")
    args = parser.parse_args()

    files = [f.resolve() for f in args.files] or packs.pack_files()
    tools, bad, library = {} if args.quick else compilers(), 0, packs.Library()
    for path in files:
        try:
            shown = path.relative_to(packs.ROOT)
        except ValueError:
            shown = path
        sections, errors = packs.read_pack(path)
        notes = []
        if not errors:
            before = len(library.problems)
            library.add(sections, str(shown))
            errors += library.problems[before:]
            for language in sections.get("codechecks", []):
                if language["syntax"] in tools:
                    errors += check_syntax(language["checks"], language["syntax"], tools[language["syntax"]])
                    notes.append("syntax-checked")
                else:
                    notes.append("not syntax-checked")
        if errors:
            bad += 1
            print(f"✗ {shown}")
            for error in errors:
                print(f"    {packs.clean_text(error)}")
            continue
        counts = []
        for name, rows in sections.items():
            many = len(rows[0]["checks"]) if name == "codechecks" else len(rows)
            word = "CodeChecks" if name == "codechecks" else name
            singular = {"affixes": "affix", "prefixes": "prefix"}.get(word, word[:-1])
            counts.append(f"{many} {singular if many == 1 else word}")
        print(f"✓ {shown}: {', '.join(counts + notes)}")

    print(f"\n{bad} of {len(files)} packs need fixing." if bad else f"\nAll {len(files)} packs are fine.")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
