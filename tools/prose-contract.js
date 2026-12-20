/**
 * Prose-contract rules for tools/validate-file-refs.js (SKF 13 layout).
 *
 * SKF's workflows are prose a model follows, and the most common defect the
 * health checks find is prose that contradicts itself or the helpers it
 * calls. These rules read the skills/ tree statically and report each defect
 * at its file and line with a one-line reason. None of them runs a helper.
 *
 * - helper-flag: a command that runs an SKF helper (`uv run {someHelper} ...`,
 *   `uv run "{skill-root}/scripts/x.py" ...`, `uv run skf-x.py ...`) passes a
 *   flag, or names a subcommand, that the helper's argparse definitions do
 *   not accept. The helper is found through the `{name}` binding (a
 *   frontmatter key, or a "`{name}` ← path" sentence) or its literal path, and
 *   its command line is read with Python's ast (HELPER_SURFACE_PY below).
 * - placeholder: a `{name}` or `<name>` in a fenced command that the skill
 *   never defines. Defined: a frontmatter key, a customize.toml or module
 *   config key, a `{name} ←` binding, a name the skill's prose gives in a
 *   backtick span (`{name}`, `<name>`, `name`), the value of a flag the
 *   file's prose names in backticks, or an entry of PLACEHOLDER_ALLOWLIST.
 * - section-ref: a section reference (`§6b`, `section 3`) that names no
 *   numbered section: of the named file for `x.md §6b`, of the file or a
 *   file next to it for a bare one (checkSectionRefs).
 * - tier-words: a heading or bold lead names tiers that its `tools.*`
 *   condition does not run at (checkTierWords), with the tools each tier
 *   requires read from the tier definitions, never written here.
 */

const fs = require('node:fs');
const path = require('node:path');

// --- Helper command lines, read statically ----------------------------------

/**
 * Reads each helper whose path the JSON list on stdin holds and prints, as one
 * JSON object keyed by path, the command line its argparse calls declare. It never
 * imports or runs a helper: it parses the source with ast and follows the
 * parser objects through assignments, loops over literal tuples, wrapper
 * functions (`common(p)`, `command("get")`) and nested definitions.
 *
 * Per helper: {parser, extra, opaque} or {error}.
 * - parser: {flags: {flag: takesValue}, positionals, abbrev, subs: {name:
 *   parser}}, or null when the helper builds no parser this reading can
 *   see. positionals counts the positional arguments a parser declares
 *   (they come before its subcommand).
 * - extra: in a helper that also reads its arguments by hand
 *   (parse_known_args, sys.argv or argv indexing), each flag literal found
 *   outside an add_argument call (`argv[i] == "--root"`); such a flag counts
 *   as accepted everywhere in that helper.
 * - opaque: why the reading may be incomplete (a computed flag or subcommand
 *   name); such a helper is not checked.
 *
 * For speed, only the top-level blocks that mention argparse are parsed; a
 * block that does not parse alone sends the whole file to ast.parse.
 */
const HELPER_SURFACE_PY = String.raw`
import ast, json, re, sys
from collections import Counter

FLAG_LITERAL = re.compile(r"""(["'])(--?[A-Za-z][A-Za-z0-9-]*)\1""")
BLOCK_START = re.compile(r"^(?:@|def |async def |class |if __name__)")
KEYWORDS = ("add_argument", "add_parser", "add_subparsers", "ArgumentParser", "parse_known_args")
# A helper that reads its arguments by hand as well as through argparse:
# parse_known_args, or argv read other than as the whole argv[1:]
ARGV_BY_HAND = re.compile(r"(?:\bin\s+(?:sys\.)?)?\bargv(?:\s*\[(?!\s*1\s*:)|\.index\()|\bin\s+(?:sys\.)?argv\b")
NO_VALUE = {"store_true", "store_false", "store_const", "append_const", "count", "help", "version"}


def reads_by_hand(src):
    if "parse_known_args" in src:
        return True
    at = src.find("argv")
    while at != -1:
        if ARGV_BY_HAND.match(src, max(0, at - 12)) or ARGV_BY_HAND.search(src[max(0, at - 12):at + 16]):
            return True
        at = src.find("argv", at + 4)
    return False


def parser_classes(src):
    names = {"ArgumentParser"}
    found = True
    while found:
        found = False
        for m in re.finditer(r"^class (\w+)\(([^)]*)\)", src, re.M):
            if m.group(1) not in names and any(re.search(r"\b" + n + r"\b", m.group(2)) for n in names):
                names.add(m.group(1))
                found = True
    return names


def relevant_module(src, classes):
    lines = src.splitlines(keepends=True)
    cuts, last = [0], ""
    for i, line in enumerate(lines):
        if i and BLOCK_START.match(line) and not last.startswith("@"):
            cuts.append(i)
        if line.strip():
            last = line
    cuts.append(len(lines))
    words = KEYWORDS + tuple(sorted(classes - {"ArgumentParser"}))
    body = []
    for a, b in zip(cuts, cuts[1:]):
        text = "".join(lines[a:b])
        if not any(w in text for w in words):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return ast.parse(src)
        ast.increment_lineno(tree, a)
        body.extend(tree.body)
    return ast.Module(body=body, type_ignores=[])


def surface(src):
    classes = parser_classes(src)
    tree = relevant_module(src, classes)
    parsers, opaque = [], []
    depth = [0]

    def kw(call, name, default):
        for k in call.keywords:
            if k.arg == name and isinstance(k.value, ast.Constant):
                return k.value.value
        return default

    def new_parser(call, child=False):
        parsers.append({"flags": {}, "subs": {}, "positionals": 0, "abbrev": kw(call, "allow_abbrev", True),
                        "help": kw(call, "add_help", True), "child": child})
        return ("parser", len(parsers) - 1)

    def builds_parser(fn):
        for m in ast.walk(fn):
            if isinstance(m, ast.Call):
                f = m.func
                if (isinstance(f, ast.Name) and f.id in classes) or (isinstance(f, ast.Attribute) and f.attr in classes):
                    return True
        return False

    def ev(e, env):
        if isinstance(e, ast.Constant):
            return ("str", e.value) if isinstance(e.value, str) else None
        if isinstance(e, ast.Name):
            return env.get(e.id)
        if isinstance(e, (ast.Tuple, ast.List)):
            return ("seq", [ev(x, env) for x in e.elts])
        if not isinstance(e, ast.Call):
            for child in ast.iter_child_nodes(e):
                if isinstance(child, ast.expr):
                    ev(child, env)
            return None
        f = e.func
        if isinstance(f, ast.Attribute):
            if f.attr in classes:
                return new_parser(e)
            recv = ev(f.value, env)
            kind = recv[0] if recv else None
            if kind == "parser" and f.attr == "add_subparsers":
                return ("subs", recv[1])
            if kind == "parser" and f.attr in ("add_argument_group", "add_mutually_exclusive_group"):
                return recv
            if kind == "subs" and f.attr == "add_parser":
                name = ev(e.args[0], env) if e.args else None
                if not (name and name[0] == "str"):
                    opaque.append("line %d: a subcommand with a computed name" % e.lineno)
                    return None
                child = new_parser(e, child=True)
                names = [name[1]]
                for k in e.keywords:
                    if k.arg == "aliases" and isinstance(k.value, (ast.List, ast.Tuple)):
                        names += [x.value for x in k.value.elts if isinstance(x, ast.Constant)]
                for n in names:
                    parsers[recv[1]]["subs"][n] = child[1]
                return child
            if f.attr == "add_argument":
                if kind != "parser":
                    opaque.append("line %d: add_argument on a parser this reading cannot follow" % e.lineno)
                    return None
                names = []
                for a in e.args:
                    v = ev(a, env)
                    if not (v and v[0] == "str"):
                        opaque.append("line %d: add_argument with a computed name" % e.lineno)
                        return None
                    names.append(v[1])
                action, nargs = kw(e, "action", None), kw(e, "nargs", None)
                takes = False if (action in NO_VALUE or nargs == 0) else ("optional" if nargs in ("?", "*") else True)
                for n in names:
                    if n.startswith("-"):
                        parsers[recv[1]]["flags"][n] = takes
                if names and not names[0].startswith("-"):
                    parsers[recv[1]]["positionals"] += 1
                return None
            for a in e.args:
                ev(a, env)
            return None
        if isinstance(f, ast.Name):
            if f.id in classes:
                return new_parser(e)
            args = [ev(a, env) for a in e.args]
            fn = env.get(f.id)
            if fn and fn[0] == "func" and depth[0] < 8:
                node, closure = fn[1], fn[2]
                local = dict(closure)
                for p, v in zip([a.arg for a in node.args.args], args):
                    if v is not None:
                        local[p] = v
                depth[0] += 1
                try:
                    return run(node.body, local)
                finally:
                    depth[0] -= 1
            return None
        for a in e.args:
            ev(a, env)
        return None

    def bind(target, value, env):
        if isinstance(target, ast.Name):
            if value is None:
                env.pop(target.id, None)
            else:
                env[target.id] = value
        elif isinstance(target, (ast.Tuple, ast.List)) and value and value[0] == "seq" and len(value[1]) == len(target.elts):
            for t, v in zip(target.elts, value[1]):
                bind(t, v, env)

    def run(body, env):
        ret = None
        for st in body:
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                env[st.name] = ("func", st, env)
            elif isinstance(st, ast.ClassDef):
                continue
            elif isinstance(st, ast.Assign):
                v = ev(st.value, env)
                for t in st.targets:
                    bind(t, v, env)
            elif isinstance(st, ast.AnnAssign) and st.value is not None:
                bind(st.target, ev(st.value, env), env)
            elif isinstance(st, ast.Return):
                if st.value is not None:
                    ret = ev(st.value, env) or ret
            elif isinstance(st, ast.For):
                it = ev(st.iter, env)
                if it and it[0] == "seq":
                    for item in it[1]:
                        bind(st.target, item, env)
                        ret = run(st.body, env) or ret
                else:
                    ret = run(st.body, env) or ret
            elif isinstance(st, (ast.If, ast.While)):
                ev(st.test, env)
                ret = run(st.body, env) or ret
                ret = run(st.orelse, env) or ret
            elif isinstance(st, (ast.With, ast.AsyncWith)):
                ret = run(st.body, env) or ret
            elif isinstance(st, ast.Try):
                for block in (st.body, *[h.body for h in st.handlers], st.orelse, st.finalbody):
                    ret = run(block, env) or ret
            else:
                for child in ast.iter_child_nodes(st):
                    if isinstance(child, ast.expr):
                        ev(child, env)
        return ret

    module_env = {}
    run(tree.body, module_env)
    for st in tree.body:
        if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)) and builds_parser(st):
            run(st.body, dict(module_env))

    def dump(i):
        p = parsers[i]
        flags = dict(p["flags"])
        if p["help"]:
            flags.update({"-h": False, "--help": False})
        return {"flags": flags, "positionals": p["positionals"], "abbrev": p["abbrev"],
                "subs": {k: dump(v) for k, v in p["subs"].items()}}

    def merge(a, b):
        out = {"flags": {**a["flags"], **b["flags"]}, "positionals": max(a["positionals"], b["positionals"]),
               "abbrev": a["abbrev"] and b["abbrev"], "subs": dict(a["subs"])}
        for k, v in b["subs"].items():
            out["subs"][k] = merge(out["subs"][k], v) if k in out["subs"] else v
        return out

    merged = None
    for i, p in enumerate(parsers):
        if not p["child"]:
            merged = dump(i) if merged is None else merge(merged, dump(i))

    declared = Counter()
    for m in ast.walk(tree):
        if isinstance(m, ast.Call) and isinstance(m.func, ast.Attribute) and m.func.attr == "add_argument":
            declared.update(a.value for a in m.args if isinstance(a, ast.Constant) and isinstance(a.value, str))
    seen = Counter(m.group(2) for m in FLAG_LITERAL.finditer(src)) if reads_by_hand(src) else Counter()
    extra = sorted(f for f, n in seen.items() if n > declared[f])
    return {"parser": merged, "extra": extra, "opaque": opaque}


out = {}
for name in json.loads(sys.stdin.buffer.read()):
    try:
        with open(name, encoding="utf-8") as handle:
            out[name] = surface(handle.read())
    except (OSError, SyntaxError, ValueError, RecursionError) as error:
        out[name] = {"error": "%s: %s" % (type(error).__name__, error)}
sys.stdout.write(json.dumps(out))
`;

/**
 * The command lines of `scripts`, read by HELPER_SURFACE_PY with `python`
 * (from tools/cli/lib/python.js). The paths go through stdin as JSON: on the
 * command line, they and the script above would near the 32,767 characters
 * Windows allows. Returns Map<path, surface>, or throws.
 */
function readHelperSurfaces(python, scripts) {
  const { spawnSync } = require('node:child_process');
  if (scripts.length === 0) return new Map();
  const [command, ...lead] = python;
  const result = spawnSync(command, [...lead, '-I', '-c', HELPER_SURFACE_PY], {
    input: JSON.stringify(scripts),
    encoding: 'utf8',
    maxBuffer: 64 * 1024 * 1024,
    timeout: 120_000,
    windowsHide: true,
  });
  // A Python that stops before it reads stdin can give both an exit status and a pipe error: the status says more.
  if (result.status) throw new Error(`the helper reader failed: ${(result.stderr || '').trim().split('\n').pop()}`);
  if (result.error) throw new Error(`the helper reader did not run: ${result.error.message}`);
  if (result.status !== 0) throw new Error(`the helper reader was stopped by ${result.signal}`);
  return new Map(Object.entries(JSON.parse(result.stdout)));
}

// --- Commands in prose -------------------------------------------------------

const FENCE = /^\s*(`{3,}|~{3,})/;
const HEREDOC = /<<-?\s*(['"]?)([A-Za-z_]\w*)\1/;

/**
 * The commands a markdown file shows: each logical line of a fenced block
 * (a trailing backslash joins the next line; a heredoc's body is skipped) and
 * each inline code span. Returns [{line, text, fenced}], line counted from 1.
 */
function commandsIn(content) {
  const lines = content.split(/\r?\n/);
  const out = [];
  let fence = null;
  let heredoc = null;
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const open = line.match(FENCE);
    if (fence === null) {
      if (open) {
        fence = open[1];
        continue;
      }
      for (const m of line.matchAll(/`([^`]+)`/g)) out.push({ line: i + 1, text: m[1], fenced: false });
      continue;
    }
    if (heredoc !== null) {
      if (line.trim() === heredoc) heredoc = null;
      continue;
    }
    if (open && open[1][0] === fence[0] && open[1].length >= fence.length && line.trim() === open[1]) {
      fence = null;
      continue;
    }
    const start = i;
    let text = line;
    while (/\\\s*$/.test(text) && i + 1 < lines.length) {
      i += 1;
      text = text.replace(/\\\s*$/, ' ') + lines[i];
    }
    const here = text.match(HEREDOC);
    if (here) heredoc = here[2];
    out.push({ line: start + 1, text, fenced: true });
  }
  return out;
}

/** The text of a markdown file outside its fenced blocks (fenced lines become empty). */
function proseOf(content) {
  let fence = null;
  return content
    .split(/\r?\n/)
    .map((line) => {
      const open = line.match(FENCE);
      if (fence === null) {
        if (open) fence = open[1];
        return fence === null ? line : '';
      }
      if (open && open[1][0] === fence[0] && open[1].length >= fence.length && line.trim() === open[1]) fence = null;
      return '';
    })
    .join('\n');
}

/** Index just past the brace that closes the one at `i` (or the end). */
function closeBrace(s, i) {
  let depth = 0;
  for (let j = i; j < s.length; j++) {
    if (s[j] === '{') depth += 1;
    else if (s[j] === '}' && --depth === 0) return j + 1;
  }
  return s.length;
}

/** Index just past the quote that closes a double-quoted string opened before `i`. */
function closeDouble(s, i) {
  for (let j = i; j < s.length; j++) {
    if (s[j] === '\\') j += 1;
    else if (s[j] === '$' && s[j + 1] === '(') j = closeParen(s, j + 2) - 1;
    else if (s[j] === '"') return j + 1;
  }
  return s.length;
}

/** Index just past the parenthesis that closes a `$(` opened before `i`. */
function closeParen(s, i) {
  let depth = 1;
  for (let j = i; j < s.length; j++) {
    switch (s[j]) {
      case "'": {
        const k = s.indexOf("'", j + 1);
        j = k === -1 ? s.length : k;
        break;
      }
      case '"': {
        j = closeDouble(s, j + 1) - 1;
        break;
      }
      case '(': {
        depth += 1;
        break;
      }
      case ')': {
        if (--depth === 0) return j + 1;
        break;
      }
      // No default
    }
  }
  return s.length;
}

/**
 * The shell words of `s` from index `i` up to the first operator (a pipe,
 * redirection, `;`, `&`, a closing parenthesis or a comment), or with
 * `across` past every operator to a comment or the end. A word keeps
 * its quotes; `quoted` says it holds a quote or a `$(...)`, whose text is
 * not a flag. A `{placeholder}` may hold spaces.
 */
function shellWords(s, i = 0, { across = false } = {}) {
  const words = [];
  // `<name>` is a placeholder, not a redirection
  const placeholderAt = (j) => (s[j] === '<' ? (s.slice(j).match(/^<[A-Za-z][\w.-]*(?: [\w.-]+)*>/)?.[0].length ?? 0) : 0);
  const ends = (j) => /\s/.test(s[j]) || ('|;&<>)'.includes(s[j]) && placeholderAt(j) === 0);
  while (i < s.length) {
    while (i < s.length && /\s/.test(s[i])) i += 1;
    if (i >= s.length || s[i] === '#') break;
    if (ends(i)) {
      if (!across) break;
      i += 1;
      continue;
    }
    const start = i;
    let quoted = false;
    while (i < s.length && !ends(i)) {
      const c = s[i];
      if (placeholderAt(i) > 0) {
        i += placeholderAt(i);
      } else if (c === "'") {
        const k = s.indexOf("'", i + 1);
        i = k === -1 ? s.length : k + 1;
        quoted = true;
      } else if (c === '"') {
        i = closeDouble(s, i + 1);
        quoted = true;
      } else if (c === '$' && s[i + 1] === '(') {
        i = closeParen(s, i + 2);
        quoted = true;
      } else if (c === '{') {
        i = closeBrace(s, i);
      } else if (c === '\\') {
        i += 2;
      } else {
        i += 1;
      }
    }
    words.push({ text: s.slice(start, i), quoted });
  }
  return words;
}

// uv's own options that may stand between `uv run` and the script
const UV_SWITCHES = new Set(['--no-project', '--quiet', '-q', '--script', '--isolated', '--frozen', '--offline']);
const UV_VALUED = new Set(['--with', '--python', '-p', '--directory', '--project']);

/**
 * Each helper run in `text`: [{script, words}], `script` the word that names
 * the helper (quotes removed) and `words` the shell words after it.
 */
function helperRuns(text) {
  const runs = [];
  for (const m of text.matchAll(/\buv run\s+/g)) {
    const words = shellWords(text, m.index + m[0].length);
    let k = 0;
    while (k < words.length && (UV_SWITCHES.has(words[k].text) || UV_VALUED.has(words[k].text))) {
      k += UV_VALUED.has(words[k].text) ? 2 : 1;
    }
    if (k >= words.length) continue;
    runs.push({ script: words[k].text.replaceAll('"', '').replaceAll("'", ''), words: words.slice(k + 1) });
  }
  return runs;
}

// --- Helper bindings ---------------------------------------------------------

const FRONTMATTER = /^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/;
const FM_SCRIPT = /^([A-Za-z_]\w*):\s*['"]?([^'"\s]+\.py)['"]?\s*$/gm;
const ARROW_SCRIPT = /\{([A-Za-z_]\w*)\}`?\s*←\s*`?([^\s`'",;)]+\.py)\b/g;
// "`{githubFetch}` is `{githubFetchHelper}`": one name stands for another
const ALIAS = /`\{([A-Za-z_]\w*)\}` is `\{([A-Za-z_]\w*)\}`/g;

/** The frontmatter block of a markdown file, or ''. */
function frontmatterOf(content) {
  const m = content.match(FRONTMATTER);
  return m ? m[1] : '';
}

/**
 * The helper names a file binds to a script: [name, value] for each
 * frontmatter key whose value is a .py path, and each "`{name}` ← path.py".
 */
function scriptBindings(content) {
  const out = [];
  for (const m of frontmatterOf(content).matchAll(FM_SCRIPT)) out.push([m[1], m[2]]);
  for (const m of content.matchAll(ARROW_SCRIPT)) out.push([m[1], m[2]]);
  return out;
}

/** The "`{a}` is `{b}`" aliases of a file: [a, b]. */
function aliasesIn(content) {
  return [...content.matchAll(ALIAS)].map((m) => [m[1], m[2]]);
}

/**
 * Build the resolver for helper words.
 *
 * @param {object} ctx - {srcDir, files: [{file, content}], mapInstalled(p), skillDirOf(file), moduleRoot}
 * @returns {(word: string, file: string) => string|null} the helper's path, or null when unknown
 */
function helperResolver(ctx) {
  const toPath = (value, file) => {
    if (value.startsWith('{project-root}/_bmad/')) return ctx.mapInstalled(value);
    if (value.startsWith('{skill-root}/')) return path.join(ctx.skillDirOf(file), value.slice('{skill-root}/'.length));
    if (value.startsWith('./') || value.startsWith('../')) return path.resolve(path.dirname(file), value);
    if (value.startsWith('scripts/')) return path.join(ctx.skillDirOf(file), value);
    if (/^skf-[\w-]+\.py$/.test(value)) return path.join(ctx.moduleRoot, value);
    return null;
  };
  const byFile = new Map();
  const bySkill = new Map();
  const global = new Map();
  const add = (map, key, name, value) => {
    if (!map.has(key)) map.set(key, new Map());
    const names = map.get(key);
    if (!names.has(name)) names.set(name, new Set());
    names.get(name).add(value);
  };
  const aliases = new Map();
  for (const { file, content } of ctx.files) {
    for (const [name, value] of scriptBindings(content)) {
      const target = toPath(value, file);
      if (!target) continue;
      add(byFile, file, name, target);
      add(bySkill, ctx.skillDirOf(file), name, target);
      add(global, '', name, target);
    }
    for (const [name, other] of aliasesIn(content)) aliases.set(`${file}\0${name}`, other);
  }
  const lookup = (map, key, name) => map.get(key)?.get(name);
  const resolveName = (name, file, hops = 0) => {
    for (const found of [lookup(byFile, file, name), lookup(bySkill, ctx.skillDirOf(file), name), lookup(global, '', name)]) {
      if (found) return found.size === 1 ? [...found][0] : null;
    }
    const other = aliases.get(`${file}\0${name}`);
    return other && hops < 4 ? resolveName(other, file, hops + 1) : null;
  };
  return (word, file) => {
    const named = word.match(/^\{([A-Za-z_]\w*)\}$/);
    if (!named) return word.endsWith('.py') ? toPath(word, file) : null;
    return resolveName(named[1], file);
  };
}

// --- Rule: flags a helper does not accept -------------------------------------

const LONG_OR_SHORT_FLAG = /^(--?[A-Za-z][A-Za-z0-9-]*)(?:=.*)?$/;
const PLAIN_WORD = /^[a-z][a-z0-9-]*$/;

/** A word as an option, with optional-argument brackets and list punctuation removed; null for none. */
function flagOf(word) {
  if (word.quoted) return null;
  const bare = word.text.replace(/^\[+/, '').replace(/[\],.]+$/, '');
  const m = bare.match(LONG_OR_SHORT_FLAG);
  return m ? m[1] : null;
}

/** The flags a parser accepts, as a Set, with the helper's hand-read flags added. */
function accepted(parser, extra) {
  return new Set([...Object.keys(parser.flags), ...extra]);
}

/** Every flag any parser of the helper declares, for a run whose subcommand cannot be told. */
function allFlags(parser) {
  const out = new Set(Object.keys(parser.flags));
  for (const sub of Object.values(parser.subs)) for (const f of allFlags(sub)) out.add(f);
  return out;
}

/**
 * Check one helper run against the helper's surface. Returns the reasons it
 * fails, [] when it passes or the helper cannot be read with certainty.
 *
 * @param {{text: string, quoted: boolean}[]} words - The shell words after the helper
 * @param {object} surface - HELPER_SURFACE_PY's entry for the helper
 * @param {string} label - How to name the helper in a reason
 */
function checkHelperRun(words, surface, label) {
  if (!surface || surface.error || !surface.parser || surface.opaque.length > 0) return [];
  const reasons = [];
  const root = surface.parser;
  const subNames = Object.keys(root.subs);
  let scope = root;
  let scopeLabel = label;
  let k = 0;
  // Root options come before the subcommand
  if (subNames.length > 0) {
    scope = null;
    while (k < words.length) {
      const flag = flagOf(words[k]);
      if (flag === null) break;
      if (!accepted(root, surface.extra).has(flag)) reasons.push(`${label} does not accept ${flag} before its subcommand`);
      const takes = root.flags[flag];
      k += takes === true && !words[k].text.includes('=') ? 2 : 1;
    }
    // The root's own positional arguments come before the subcommand too
    for (let n = 0; n < root.positionals && k < words.length && flagOf(words[k]) === null; n++) k += 1;
    const word = words[k];
    if (word && !word.quoted && PLAIN_WORD.test(word.text)) {
      if (root.subs[word.text]) {
        scope = root.subs[word.text];
        scopeLabel = `${label} ${word.text}`;
      } else {
        reasons.push(`${label} has no subcommand ${word.text} (it has ${subNames.join(', ')})`);
        return reasons;
      }
      k += 1;
    }
  }
  const allowed = scope ? accepted(scope, surface.extra) : new Set([...allFlags(root), ...surface.extra, '-h', '--help']);
  for (const word of words.slice(k)) {
    const flag = flagOf(word);
    if (flag === null || allowed.has(flag)) continue;
    reasons.push(`${scopeLabel} does not accept ${flag}`);
  }
  return reasons;
}

/**
 * Rule helper-flag over the markdown files of a tree.
 *
 * @param {object} ctx - {files: [{file, content}], python, resolveHelper(word, file)}
 * @returns {{issues: {file, line, rule, ref, reason}[], skipped?: string}}
 */
function checkHelperFlags(ctx) {
  const runs = [];
  for (const { file, content } of ctx.files) {
    for (const cmd of commandsIn(content)) {
      for (const run of helperRuns(cmd.text)) {
        const script = ctx.resolveHelper(run.script, file);
        if (script && fs.existsSync(script)) runs.push({ file, line: cmd.line, script, words: run.words, word: run.script });
      }
    }
  }
  if (runs.length === 0) return { issues: [] };
  if (!ctx.python) return { issues: [], skipped: 'no Python 3.11 or later was found to read the helpers' };
  let surfaces;
  try {
    surfaces = readHelperSurfaces(ctx.python, [...new Set(runs.map((r) => r.script))]);
  } catch (error) {
    return { issues: [], skipped: error.message };
  }
  const issues = [];
  const seen = new Set();
  for (const run of runs) {
    const label = path.basename(run.script);
    for (const reason of checkHelperRun(run.words, surfaces.get(run.script), label)) {
      const key = `${run.file}:${run.line}:${reason}`;
      if (seen.has(key)) continue;
      seen.add(key);
      issues.push({ file: run.file, line: run.line, rule: 'helper-flag', ref: run.word, reason });
    }
  }
  return { issues };
}

// --- Rule: placeholders a fenced command uses that nothing defines ------------

// A fenced line that runs a command: its first word is a program or a helper
const COMMAND_HEAD =
  /^\s*(?:\$\s+)?(?:[A-Za-z_]\w*=\S*\s+)*(?:uv|uvx|python3?|node|npx|npm|git|gh|mkdir|mktemp|rm|cp|mv|ln|cat|printf|echo|test|ls|find|jq|curl|qmd|ccc|ast-grep|sg|tessl|bash|sh|cd|touch|sed|grep|head|tail|wc|sort|xargs|diff|tar|chmod|readlink|realpath|date|\{\w+(?:Helper|Script)\})(?=\s|$)|^\s*[A-Za-z_]\w*=\$\(/;
// `${VAR}` is the shell's own variable, not a placeholder
const BRACE_PLACEHOLDER = /(?<![{$])\{([A-Za-z_][\w-]*)\}(?!\})/g;
// One word between angle brackets; `<the halt message>` describes itself
const ANGLE_PLACEHOLDER = /<([A-Za-z][\w.-]*)>/g;
// A backtick span that names a value: `{x}`, `<x>`, `x` or `a.b.x`
const NAMED_SPAN = /`(?:\{([A-Za-z_][\w-]*)\}|<([A-Za-z][\w.-]*)>|([A-Za-z_][\w-]*(?:\.[\w-]+)*))`/g;
const ARROW_BINDING = /\{([A-Za-z_][\w-]*)\}`?(?:\*\*)?\s*←/g;

// BMAD's own config keys that SKF's preflight binds besides the module's
// (bmod.toml's config_questions and config_defaults), and the two roots
// every path starts from.
const GLOBAL_NAMES = [
  'project-root',
  'skill-root',
  'output_folder',
  'project_name',
  'author_name',
  'user_name',
  'communication_language',
  'document_output_language',
];

/**
 * Placeholders a fenced command uses whose meaning the prose gives only in
 * words, keyed `<file under skills/> <placeholder>`. Each is a real
 * exception: a list template's items, or the loop value of a call the prose
 * runs once per item. Add one only with its reason; name the value in the
 * prose instead when a name reads naturally.
 */
const PLACEHOLDER_ALLOWLIST = new Map([
  // printf '%s' '["{url-1}", "{url-2}", "..."]': the JSON list of the URLs the step collected
  ['skf-create-skill/references/step-doc-sources.md {url-1}', 'a list template'],
  ['skf-create-skill/references/step-doc-sources.md {url-2}', 'a list template'],
]);

/** The config keys bmod.toml declares (config_questions' keys and config_defaults). */
function recordConfigKeys(bmodToml) {
  const keys = [];
  let table = '';
  let multiline = false; // inside a """ or ''' string, no line is a header or a key
  for (const line of bmodToml.split(/\r?\n/)) {
    const quotes = (line.match(/"""|'''/g) ?? []).length;
    if (multiline) {
      if (quotes % 2 === 1) multiline = false;
      continue;
    }
    if (quotes % 2 === 1) multiline = true;
    const header = line.match(/^\s*\[\[?([^\]]+)\]\]?\s*$/);
    if (header) {
      table = header[1].trim();
      continue;
    }
    const kv = line.match(/^\s*([A-Za-z_]\w*)\s*=\s*"?([^"]*)"?/);
    if (!kv) continue;
    if (table === 'bmod.config_questions' && kv[1] === 'key') keys.push(kv[2]);
    if (table === 'bmod.config_defaults') keys.push(kv[1]);
  }
  return keys;
}

/**
 * The names each skill defines: frontmatter keys, customize.toml keys, values
 * its prose names in a backtick span, and `{x} ←` bindings. Shared files
 * (the record folder) define for every skill and read every skill's names.
 *
 * @param {object} ctx - {files: [{file, content}], tomls: [{file, content}], skillDirOf, recordDir, isProse(file), globals: string[]}
 * @returns {(name: string, file: string) => boolean}
 */
function definedNames(ctx) {
  const bySkill = new Map();
  const all = new Set(ctx.globals);
  const add = (file, name) => {
    const skill = ctx.skillDirOf(file);
    if (!bySkill.has(skill)) bySkill.set(skill, new Set());
    bySkill.get(skill).add(name);
    all.add(name);
  };
  for (const { file, content } of ctx.files) {
    for (const m of frontmatterOf(content).matchAll(/^([A-Za-z_][\w-]*):/gm)) add(file, m[1]);
    for (const m of content.matchAll(ARROW_BINDING)) add(file, m[1]);
    if (!ctx.isProse(file)) continue;
    for (const m of proseOf(content).matchAll(NAMED_SPAN)) {
      const name = m[1] || m[2] || m[3];
      add(file, name);
      add(file, name.split('.').pop());
    }
  }
  for (const { file, content } of ctx.tomls) {
    for (const m of content.matchAll(/^\s*([a-z_]\w*)\s*=/gm)) add(file, m[1]);
  }
  const globals = new Set(ctx.globals);
  const shared = bySkill.get(ctx.recordDir) ?? new Set();
  return (name, file) => {
    if (globals.has(name) || shared.has(name)) return true;
    const skill = ctx.skillDirOf(file);
    return skill === ctx.recordDir ? all.has(name) : Boolean(bySkill.get(skill)?.has(name));
  };
}

/** The flag a placeholder is the value of in a command (`--flag "<x>"`, `--flag=<x>`), or null. */
function flagBefore(words, token) {
  for (let k = 0; k < words.length; k++) {
    if (!words[k].text.includes(token)) continue;
    const own = words[k].text.match(/^\[?(--[A-Za-z][\w-]*)=/);
    if (own) return own[1];
    return k > 0 ? flagOf(words[k - 1]) : null;
  }
  return null;
}

/**
 * Rule placeholder: each `{name}` or `<name>` a fenced command uses must be
 * defined (definedNames), be the value of a flag the file's prose names
 * (`--flag` in backticks, where the prose says what it takes), or be on the
 * allowlist.
 *
 * @param {object} ctx - definedNames' ctx, plus srcDir
 * @returns {{file, line, rule, ref, reason}[]}
 */
function checkPlaceholders(ctx) {
  const isDefined = definedNames(ctx);
  const issues = [];
  for (const { file, content } of ctx.files) {
    if (!ctx.isStep(file)) continue;
    const prose = proseOf(content);
    const rel = path.relative(ctx.srcDir, file).split(path.sep).join('/');
    const seen = new Set();
    for (const cmd of commandsIn(content)) {
      if (!cmd.fenced || !COMMAND_HEAD.test(cmd.text)) continue;
      const text = cmd.text.replace(HEREDOC, '');
      const words = shellWords(text, 0, { across: true });
      const found = [
        ...[...text.matchAll(BRACE_PLACEHOLDER)].map((m) => [`{${m[1]}}`, m[1]]),
        ...[...text.matchAll(ANGLE_PLACEHOLDER)].map((m) => [`<${m[1]}>`, m[1]]),
      ];
      for (const [token, name] of found) {
        if (isDefined(name, file) || isDefined(name.split('.').pop(), file)) continue;
        if (PLACEHOLDER_ALLOWLIST.has(`${rel} ${token}`)) continue;
        const flag = flagBefore(words, token);
        if (flag && new RegExp(String.raw`\x60${flag}(?=[\s\x60=])`).test(prose)) continue;
        const key = `${cmd.line} ${token}`;
        if (seen.has(key)) continue;
        seen.add(key);
        issues.push({
          file,
          line: cmd.line,
          rule: 'placeholder',
          ref: token,
          reason: `${token} in a command is defined nowhere: no frontmatter key, binding, config key or prose of the skill names it`,
        });
      }
    }
  }
  return issues;
}

// --- Rule: section references that do not resolve -----------------------------

// A numbered section: `### 3b. Title`, `### §3. Title`, or a bold lead `**6a. Title.**`
const SECTION_HEADING = /^(?:#{1,6} +(?:\*\*)?|\*\*)§?(\d+[a-z]?)(?:\.\d+)*[.:)]?(?:\*\*)?\s/;
// A file that is itself a section of another: `# Step 5b §7: Split an Oversized Body`
const OWN_SECTION = /^# .*?§(\d+[a-z]?)\b/;
// `§6b`, `§2.1` (section 2), `section 3`
const SECTION_REF = /(?:§|\bsection )(\d+[a-z]?)(?:\.\d+)*/g;
// `x.md §4`, `` `x.md`'s §4 ``, `(x.md §4`
const NAMED_BEFORE = /([\w.-]+\.md)`?\)?(?:'s)?\s*$/;
// `§4 of x.md`
const NAMED_AFTER = /^\s+of\s+`?([\w.-]+\.md)\b/;
// What joins a ref to the one before it, whose file it shares: `x.md §4 and §4a`, `§2b/§1b`, `§3 to §5c`
const JOINED = /^[\s`*]*(?:,|\/|and|or|to|through|then|,\s*and|,\s*or)?[\s`*]*$/;
// Words earlier on the line that place a bare ref in another file than its own
// or its neighbours: a step, a helper or a skill, a file a placeholder names,
// the file that loaded this one, or a possessive (`its §6`, `step 1's §4`).
const ELSEWHERE =
  /\.md\b|\{\w*(?:File|Data|Step\w*|Helper)\}|\bsteps? \d|skf-[a-z]|\b(?:its|their|whose)\s+$|'s\s+$|\bcaller|\bparent|loaded this file|\bsub-?step|\bphase\b|\bMode Routing|On Activation|Workflow Rules/i;

/** The markdown file names `content` mentions (`x.md`, `references/x.md` gives x.md). */
function mdNames(content) {
  const names = [];
  for (let i = content.indexOf('.md'); i !== -1; i = content.indexOf('.md', i + 3)) {
    if (/\w/.test(content[i + 3] ?? '')) continue;
    let start = i;
    while (start > 0 && /[\w.-]/.test(content[start - 1])) start -= 1;
    if (start < i) names.push(content.slice(start, i + 3));
  }
  return names;
}

/** The section ids a file declares (lower case), fenced code left out. */
function sectionsOf(content) {
  const ids = new Set();
  let fence = null;
  for (const line of content.split(/\r?\n/)) {
    const marker = line.match(FENCE);
    if (marker) {
      if (fence === null) fence = marker[1][0];
      else if (marker[1][0] === fence) fence = null;
      continue;
    }
    if (fence !== null) continue;
    const m = line.match(SECTION_HEADING) || line.match(OWN_SECTION);
    if (m) ids.add(m[1].toLowerCase());
  }
  return ids;
}

const escapeRegExp = (s) => s.replaceAll(/[.*+?^${}()|[\]\\]/g, String.raw`\$&`);

/**
 * Rule section-ref: a section a file names must exist. `x.md §N` (or
 * `§N of x.md`) must name a section of x.md, when the name finds one file:
 * the skill's own, else the only one in the tree. A bare `§N` or `section N`
 * must name a section of the file itself or of a file next to it, one it
 * loads or one that loads it, since a file loaded by a step often names the
 * step's sections. Not checked: a ref the line places elsewhere (a step, a
 * skill, a helper, `its §6`), and a file with no numbered section, whose refs
 * all name another file's.
 *
 * @param {object} ctx - {files: [{file, content}], skillDirOf, recordDir}
 * @returns {{file, line, rule, ref, reason}[]}
 */
function checkSectionRefs(ctx) {
  const sections = new Map();
  const mentions = new Map();
  const skillOf = new Map();
  const byBase = new Map();
  const stemsBySkill = new Map();
  for (const { file, content } of ctx.files) {
    sections.set(file, sectionsOf(content));
    mentions.set(file, new Set(mdNames(content)));
    const base = path.basename(file);
    if (!byBase.has(base)) byBase.set(base, []);
    byBase.get(base).push(file);
    const skill = ctx.skillDirOf(file);
    skillOf.set(file, skill);
    if (!stemsBySkill.has(skill)) stemsBySkill.set(skill, new Set());
    stemsBySkill.get(skill).add(base.replace(/\.md$/, ''));
  }
  const skillNames = [...stemsBySkill.keys()]
    .map((skill) => path.basename(skill))
    .filter((name) => name.startsWith('skf-'))
    .map((name) => name.slice(4));
  // the files next to `file`: itself, and each file of its skill (or of the
  // record folder) that it names or that names it
  const neighbours = (file) => {
    const skill = skillOf.get(file);
    const base = path.basename(file);
    const found = [file];
    for (const [other, otherSkill] of skillOf) {
      if (other === file || (skill !== otherSkill && skill !== ctx.recordDir && otherSkill !== ctx.recordDir)) continue;
      if (mentions.get(file).has(path.basename(other)) || mentions.get(other).has(base)) found.push(other);
    }
    return found;
  };
  const resolve = (from, base) => {
    const candidates = byBase.get(base) ?? [];
    const own = candidates.filter((c) => skillOf.get(c) === skillOf.get(from));
    if (own.length === 1) return own[0];
    return candidates.length === 1 ? candidates[0] : null;
  };
  const issues = [];
  for (const { file, content } of ctx.files) {
    // another file of the skill named by its stem: `identify-units, whose §7`
    const others = [...stemsBySkill.get(skillOf.get(file))].filter((stem) => stem !== path.basename(file, '.md') && stem.length > 3);
    const stems =
      others.length > 0 ? new RegExp(String.raw`(?<![\w-])(?:${others.map((stem) => escapeRegExp(stem)).join('|')})(?![\w-])`) : null;
    let around = null;
    let fence = null;
    for (const [index, line] of content.split(/\r?\n/).entries()) {
      const marker = line.match(FENCE);
      if (marker) {
        if (fence === null) fence = marker[1][0];
        else if (marker[1][0] === fence) fence = null;
        continue;
      }
      if (fence !== null) continue;
      let previousEnd = -1;
      let previousTarget = null;
      for (const m of line.matchAll(SECTION_REF)) {
        const id = m[1].toLowerCase();
        const before = line.slice(0, m.index);
        const end = m.index + m[0].length;
        let target; // a file, 'near' for a bare ref, or null when not checked
        if (previousEnd >= 0 && JOINED.test(line.slice(previousEnd, m.index))) target = previousTarget;
        else {
          const named = before.slice(-80).match(NAMED_BEFORE) || line.slice(end, end + 80).match(NAMED_AFTER);
          if (named) target = resolve(file, named[1]);
          else if (ELSEWHERE.test(before) || skillNames.some((name) => before.includes(name)) || stems?.test(before)) target = null;
          else target = 'near';
        }
        previousEnd = end;
        previousTarget = target;
        if (target === null) continue;
        if (target === 'near') {
          if (sections.get(file).size === 0) continue;
          around ??= neighbours(file);
          if (around.some((other) => sections.get(other).has(id))) continue;
          issues.push({
            file,
            line: index + 1,
            rule: 'section-ref',
            ref: m[0],
            reason: `${m[0]} names no section of this file or of a file it loads or that loads it`,
          });
        } else {
          if (sections.get(target).size === 0 || sections.get(target).has(id)) continue;
          issues.push({ file, line: index + 1, rule: 'section-ref', ref: m[0], reason: `${path.basename(target)} has no section ${m[1]}` });
        }
      }
    }
  }
  return issues;
}

// --- Rule: tier words a lead gives that its condition contradicts ---------------

const TIER_NAME = String.raw`(?:Quick|Forge\+|Forge|Deep)(?![\w+])`;
// `Forge+ and Deep`, `Forge, Forge+ and Deep tier`, `Forge tier and above`, `Forge+/Deep`
const TIER_RUN = new RegExp(
  String.raw`${TIER_NAME}(?:\s*(?:,\s*and|,\s*or|,|\/|and|or)\s*${TIER_NAME})*(?:\s+[Tt]iers?)?(?:\s+(?:and above|or above|or higher))?`,
  'g',
);
const TIER_ROW = /^\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|/gm;
// `tools.ccc` is true, `tools.ccc: true`, `tools.qmd` false
const TOOL_TEST = /`tools\.(\w+)(?::\s*(true|false))?`(?:\s+(?:is\s+)?(true|false))?/g;
// a lead in bold at the start of a line or list item, and the rest of its paragraph
const BOLD_LEAD = /^\s*(?:[-*] |\d+\. )?\*\*(.+?)\*\*(.*)$/;
const HEADING_LEAD = /^#{1,6} +(.+)$/;

/**
 * The tools each tier requires: the Requirements column of the tier table in
 * the tier definitions (knowledge/progressive-capability.md: `| Forge+ |
 * ast-grep + ccc | ... |`), each tool by its key in tool-requirements.yaml,
 * the key forge-tier.yaml's `tools.*` uses (`gh` is gh_cli).
 *
 * @param {string} table - the markdown that holds the tier table
 * @param {object} tools - tool-requirements.yaml's `tools`
 * @returns {{tiers: string[], needs: Map<string, Set<string>>} | {error: string}}
 */
function tierRequirements(table, tools) {
  const keyOf = new Map(Object.entries(tools ?? {}).map(([key, tool]) => [tool?.name, key]));
  const tiers = [];
  const needs = new Map();
  for (const [, tier, cell] of table.matchAll(TIER_ROW)) {
    if (!new RegExp(String.raw`^${TIER_NAME}$`).test(tier)) continue;
    const names = /^no tools/i.test(cell)
      ? []
      : cell
          .replace(/\s+available$/i, '')
          .split('+')
          .map((name) => name.trim());
    const unknown = names.find((name) => !keyOf.has(name));
    if (unknown !== undefined) return { error: `the tier table names ${unknown}, which tool-requirements.yaml does not list` };
    tiers.push(tier);
    needs.set(tier, new Set(names.map((name) => keyOf.get(name))));
  }
  return tiers.length > 0 ? { tiers, needs } : { error: 'the tier definitions hold no tier table' };
}

/**
 * The tiers `text` names, in tier order. A run of two or more names counts,
 * and a lone name beside "tier" (`Deep Tier Only`); `Forge tier and above`
 * names each tier from Forge on.
 */
function tiersNamed(text, order) {
  const named = new Set();
  for (const run of text.matchAll(TIER_RUN)) {
    const names = run[0].match(new RegExp(TIER_NAME, 'g'));
    if (names.length < 2 && !/\btiers?\b/i.test(run[0])) continue;
    const from = /(?:above|higher)$/.test(run[0]) ? order.indexOf(names[0]) : -1;
    for (const tier of from === -1 ? names : order.slice(from)) named.add(tier);
  }
  return order.filter((tier) => named.has(tier));
}

const joinTiers = (tiers) => (tiers.length > 1 ? `${tiers.slice(0, -1).join(', ')} and ${tiers.at(-1)}` : (tiers[0] ?? 'no tier'));

/**
 * Rule tier-words: a heading or bold lead that names tiers (`**CCC check
 * (Forge+ and Deep).**`) must name the tiers its condition runs at. The
 * condition is the first sentence after the lead (the next paragraph after
 * a heading) that tests `tools.*`: it runs at the tiers it names itself
 * (`the tier is Forge+ or Deep and `tools.ccc` is true`), else at the tiers
 * that require every tool it tests. A condition that tests a tool false, or
 * one tool or another, is not checked.
 *
 * @param {object} ctx - {files: [{file, content}], requirements: () => tierRequirements' result}
 * @returns {{file, line, rule, ref, reason}[]}
 */
function checkTierWords(ctx) {
  const leads = [];
  for (const { file, content } of ctx.files) {
    const lines = content.split(/\r?\n/);
    let fence = null;
    for (const [index, line] of lines.entries()) {
      const marker = line.match(FENCE);
      if (marker) {
        if (fence === null) fence = marker[1][0];
        else if (marker[1][0] === fence) fence = null;
        continue;
      }
      if (fence !== null) continue;
      let lead;
      let rest;
      const bold = line.match(BOLD_LEAD);
      const heading = line.match(HEADING_LEAD);
      if (bold) [, lead, rest] = bold;
      else if (heading) {
        lead = heading[1];
        rest = lines.slice(index + 1).find((next) => next.trim() !== '') ?? '';
      } else continue;
      if (!new RegExp(TIER_NAME).test(lead)) continue;
      const sentence = rest.split(/\.\s+(?=[A-Z*`])/)[0];
      const tests = [...sentence.matchAll(TOOL_TEST)];
      if (tests.length === 0 || tests.some((m) => (m[2] || m[3]) === 'false') || /`\s+or\s+`tools\./.test(sentence)) continue;
      leads.push({ file, line: index + 1, lead, sentence, tools: [...new Set(tests.map((m) => m[1]))] });
    }
  }
  if (leads.length === 0) return [];
  const requirements = ctx.requirements();
  if (requirements.error) {
    return [
      { file: leads[0].file, line: leads[0].line, rule: 'tier-words', ref: '', reason: `the rule could not run: ${requirements.error}` },
    ];
  }
  const { tiers, needs } = requirements;
  const issues = [];
  for (const { file, line, lead, sentence, tools } of leads) {
    const named = tiersNamed(lead, tiers);
    if (named.length === 0) continue;
    const own = tiersNamed(sentence.replaceAll(/`[^`]*`/g, ''), tiers);
    const runs = own.length > 0 ? own : tiers.filter((tier) => tools.every((tool) => needs.get(tier).has(tool)));
    if (runs.join(',') === named.join(',')) continue;
    const tested = tools.map((tool) => `tools.${tool}`).join(' and ');
    issues.push({
      file,
      line,
      rule: 'tier-words',
      ref: named.join(','),
      reason:
        own.length > 0
          ? `the lead names ${joinTiers(named)} but its condition names ${joinTiers(own)}`
          : `the lead names ${joinTiers(named)} but its condition tests ${tested}, which ${runs.length === 0 ? 'no tier requires' : `only ${joinTiers(runs)} require${runs.length === 1 ? 's' : ''}`}`,
    });
  }
  return issues;
}

module.exports = {
  HELPER_SURFACE_PY,
  GLOBAL_NAMES,
  checkHelperFlags,
  checkPlaceholders,
  checkHelperRun,
  checkSectionRefs,
  checkTierWords,
  commandsIn,
  helperResolver,
  helperRuns,
  proseOf,
  readHelperSurfaces,
  recordConfigKeys,
  scriptBindings,
  sectionsOf,
  shellWords,
  tierRequirements,
  tiersNamed,
};
