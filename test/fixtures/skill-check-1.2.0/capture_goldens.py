#!/usr/bin/env python3
"""Capture the skill-check 1.2.0 goldens that tests/bmod-skf/test_skf_skill_check.py compares against.

Run once, by hand, with Node and network (npx downloads skill-check@1.2.0 the
first time); the tests themselves never run Node:

    python3 test/fixtures/skill-check-1.2.0/capture_goldens.py [--only ID]... [--js]

`--only ID` recaptures one golden and `--js` the JavaScript goldens alone. A
partial recapture first checks that Node, ICU, the locale and the yaml copy
are the ones goldens/_capture.json records, and refuses otherwise, then
records the recapture there. Node's localeCompare follows LANG and LC_ALL,
so both are pinned to en_US.UTF-8 for every Node and npx call.

For each entry of manifest.json it builds the corpus (upstream/ plus every file
of synthetic.json) in a fresh temporary folder, runs

    npx -y skill-check@1.2.0 <args> [--no-security-scan for check]

there, and writes goldens/<id>.json: the exit code, stdout, stderr and, for a
`fix` entry, every file under the target after the run (the target itself
when it is a file). From js_cases.json it
also writes goldens/_javascript.json, JavaScript's own answers: the `yaml`
package's parse of each YAML snippet (with the `yaml` copy skill-check 1.2.0
resolved), localeCompare and code-unit sort orders, Number to string and
String() of parsed values; and goldens/_capture.json with the date and the
tool versions.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGE = "skill-check@1.2.0"


def build_corpus(dest: Path) -> None:
    shutil.copytree(HERE / "upstream", dest / "upstream")
    synthetic = json.loads((HERE / "synthetic.json").read_text(encoding="utf-8"))
    for rel, content in synthetic.items():
        path = dest / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode("utf-8"))
    # symlinks.json: link path -> link target (relative), for the symlink cases.
    for rel, target in json.loads((HERE / "symlinks.json").read_text(encoding="utf-8")).items():
        link = dest / rel
        link.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(target.replace("/", os.sep), link, target_is_directory=(link.parent / target).is_dir())


LOCALE = "en_US.UTF-8"


def env() -> dict:
    out = {k: v for k, v in os.environ.items() if k not in ("CI", "FORCE_COLOR")}
    out.update({"NO_COLOR": "1", "SKILL_CHECK_NO_BANNER": "1", "LANG": LOCALE, "LC_ALL": LOCALE})
    return out


def run(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    npx = shutil.which("npx")
    if npx is None:
        sys.exit("npx not found on PATH")
    cmd = [npx, "-y", PACKAGE, *args]
    if args and args[0] == "check":
        cmd.append("--no-security-scan")
    return subprocess.run(cmd, cwd=cwd, env=env(), capture_output=True, text=True, encoding="utf-8")


def snapshot(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes().decode("utf-8", errors="replace")
        for p in sorted(root.rglob("*")) if p.is_file()
    }


def capture(entry: dict) -> dict:
    with tempfile.TemporaryDirectory(prefix="skf-skill-check-golden-") as tmp:
        corpus = Path(tmp) / "corpus"
        corpus.mkdir()
        build_corpus(corpus)
        proc = run(entry["args"], corpus)
        out = {"id": entry["id"], "args": entry["args"], "exitCode": proc.returncode,
               "stdout": proc.stdout, "stderr": proc.stderr}
        if entry.get("fix"):
            target = corpus / entry["args"][1]
            if target.is_file():  # a SKILL.md given as the target
                out["files"] = {entry["args"][1]: target.read_bytes().decode("utf-8", errors="replace")}
            else:
                out["files"] = {
                    f"{entry['args'][1]}/{rel}": text for rel, text in snapshot(target).items()
                }
        return out


def skill_check_dir() -> Path:
    """The installed skill-check 1.2.0 npx resolved (its node_modules holds the yaml copy it uses)."""
    cache = subprocess.run(["npm", "config", "get", "cache"], capture_output=True, text=True).stdout.strip()
    for pkg in sorted(Path(cache, "_npx").glob("*/node_modules/skill-check/package.json")):
        if json.loads(pkg.read_text()).get("version") == "1.2.0":
            return pkg.parent
    sys.exit("skill-check 1.2.0 not found in the npx cache: run any npx -y skill-check@1.2.0 command first")


NODE_JS_GOLDENS = r"""
const path = require('node:path');
const fs = require('node:fs');
const [skillCheckDir, casesFile] = process.argv.slice(1);
const yamlEntry = require.resolve('yaml', { paths: [skillCheckDir] });
const YAML = require(yamlEntry);
const yamlVersion = JSON.parse(fs.readFileSync(path.join(path.dirname(yamlEntry), '..', 'package.json'), 'utf8')).version;
function enc(v, active = new Set()) {
  if (v === null) return { t: 'null' };
  if (typeof v === 'object') {
    if (active.has(v)) return { t: 'cycle' };
    active.add(v);
    try {
      if (Array.isArray(v)) return { t: 'list', v: v.map((x) => enc(x, active)) };
      return { t: 'map', v: Object.keys(v).map((k) => [k, enc(v[k], active)]) };
    } finally {
      active.delete(v);
    }
  }
  switch (typeof v) {
    case 'string': return { t: 'str', v };
    case 'number': return { t: 'num', v: String(v) };
    case 'boolean': return { t: 'bool', v };
    default: return { t: typeof v };
  }
}
const cases = JSON.parse(fs.readFileSync(casesFile, 'utf8'));
const prevWarn = process.emitWarning;
process.emitWarning = () => {};
const yamlOut = cases.yaml.map((src) => {
  try { return { src, ok: true, value: enc(YAML.parse(src)) }; }
  catch (e) { return { src, ok: false, error: String(e && e.message).split('\n')[0] }; }
});
process.emitWarning = prevWarn;
const locale = [...cases.locale].sort((a, b) => a.localeCompare(b));
const codeUnit = [...cases.locale].sort();
const numbers = cases.numbers.map((s) => [s, String(Number(s))]);
const strings = cases.strings.map((s) => [s, String(YAML.parse(s))]);
process.stdout.write(JSON.stringify({ yamlVersion, nodeVersion: process.version,
  icu: process.versions.icu, locale: Intl.DateTimeFormat().resolvedOptions().locale,
  yaml: yamlOut, localeSort: locale, codeUnitSort: codeUnit, numbers, strings }, null, 1) + '\n');
"""


def capture_js_goldens(out_dir: Path) -> dict:
    node = shutil.which("node")
    if node is None:
        sys.exit("node not found on PATH")
    proc = subprocess.run(
        [node, "-e", NODE_JS_GOLDENS, str(skill_check_dir()), str(HERE / "js_cases.json")],
        capture_output=True, text=True, encoding="utf-8", check=True, env=env(),
    )
    data = json.loads(proc.stdout)
    (out_dir / "_javascript.json").write_text(json.dumps(data, indent=1, ensure_ascii=True) + "\n", encoding="utf-8")
    return data


def versions() -> dict:
    """Node, ICU, locale and yaml as the capture sees them (one node call)."""
    node = shutil.which("node")
    if node is None:
        sys.exit("node not found on PATH")
    script = (
        "const y=require(require('node:path').join(require.resolve('yaml',{paths:[process.argv[1]]}),"
        "'..','..','package.json'));"
        "console.log(JSON.stringify({node:process.version,icu:process.versions.icu,"
        "locale:Intl.DateTimeFormat().resolvedOptions().locale,yaml:y.version}))"
    )
    proc = subprocess.run([node, "-e", script, str(skill_check_dir())], capture_output=True, text=True,
                          encoding="utf-8", check=True, env=env())
    return json.loads(proc.stdout)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", action="append", default=[], help="capture only this golden id")
    parser.add_argument("--js", action="store_true", help="capture only the JavaScript goldens")
    opts = parser.parse_args()
    manifest = json.loads((HERE / "manifest.json").read_text(encoding="utf-8"))["goldens"]
    out_dir = HERE / "goldens"
    out_dir.mkdir(exist_ok=True)
    partial = bool(opts.only or opts.js)
    meta_path = out_dir / "_capture.json"
    if partial:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        now = versions()
        drift = {k: (meta[k], now[k]) for k in ("node", "icu", "locale", "yaml") if meta[k] != now[k]}
        if drift:
            sys.exit(f"refusing a partial recapture: the environment differs from _capture.json: {drift}")
        unknown = set(opts.only) - {e["id"] for e in manifest}
        if unknown:
            sys.exit(f"unknown golden id(s): {sorted(unknown)}")
    for entry in manifest:
        if partial and entry["id"] not in opts.only:
            continue
        data = capture(entry)
        (out_dir / f"{entry['id']}.json").write_text(
            json.dumps(data, indent=1, ensure_ascii=True) + "\n", encoding="utf-8"
        )
        print(f"{entry['id']}: exit {data['exitCode']}")
    if not partial or opts.js:
        js = capture_js_goldens(out_dir)
    if partial:
        meta.setdefault("recaptured", []).append({
            "date": datetime.date.today().isoformat(),
            "ids": sorted(opts.only) + (["_javascript"] if opts.js else []),
        })
        meta["goldens"] = len(manifest)
    else:
        npx_version = subprocess.run([shutil.which("npx"), "--version"], capture_output=True, text=True).stdout.strip()
        meta = {
            "captured": datetime.date.today().isoformat(),
            "command": f"npx -y {PACKAGE} <args> (--no-security-scan added to check)",
            "env": f"NO_COLOR=1 SKILL_CHECK_NO_BANNER=1 LANG=LC_ALL={LOCALE}, CI unset, cwd = a fresh copy of the corpus",
            "npx": npx_version,
            "node": js["nodeVersion"],
            "icu": js["icu"],
            "locale": js["locale"],
            "yaml": js["yamlVersion"],
            "goldens": len(manifest),
        }
    meta_path.write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
