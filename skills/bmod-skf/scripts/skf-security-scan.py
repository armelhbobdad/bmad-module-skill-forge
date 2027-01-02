# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""SKF Security Scan: SKF's built-in, keyless security checks of a skill package.

Quick Skill, Create Skill, Update Skill and Create Stack Skill run this
helper on the skill package they wrote. It reads the package's files and
never runs, imports or uploads any of them: the checks need no account, no
token and no network, so nothing leaves the machine. They replace the Snyk
Agent Scan SKF ran before 14.0.

  run    read the package and print one JSON result.
  parse  read a saved `run` stdout and exit code the way a step reads them
         (for tests, and for reading a scan again by hand).

The checks. Each finding names one rule and a severity: `high` states the
problem as a fact, `review` marks a pattern that has legitimate uses (a
vendor installer, a quoted example, a template comment), so a person
should look at it.

  unicode.invisible   invisible or direction-changing characters. high:
                      Unicode tag characters and runs of variation selectors
                      (the text they hide is decoded into the finding), a
                      BiDi override (U+202D, U+202E), any BiDi control in a
                      script file, an unbalanced BiDi control or a
                      left-to-right embedding or isolate in a code example,
                      a run of zero-width characters, and a run of eight or
                      more direction marks (LRM, RLM, ALM), U+206A to U+206F
                      or soft hyphens.
                      review: a lone zero-width character in Latin text, a
                      mid-text byte order mark, an unbalanced BiDi control
                      or an embedding or isolate in Latin prose, a lone
                      supplementary variation selector, a run mixing U+FE0E
                      and U+FE0F. Right-to-left text, first-strong
                      isolates (what i18n libraries print), emoji sequences,
                      ideographic variation sequences, joiners inside
                      complex scripts, a zero-width space between CJK or
                      Thai words, fewer than eight direction marks or soft
                      hyphens in a row and a doubled U+FE0F (or U+FE0E) give
                      no finding.
  secret.patterns     high: provider tokens (AWS, GitHub, Slack, OpenAI,
                      Anthropic, Stripe live keys, Google API keys, Hugging
                      Face, GitLab, npm, PyPI, SendGrid, Groq, DigitalOcean,
                      Shopify, and the AI and developer tools in KEY_PREFIXES),
                      quoted or not, and private key blocks that hold key
                      material, an encrypted one with its header lines too
                      (those lines are read like any other text).
                      review: a high-entropy value assigned to a secret-like
                      name, quoted or not (.env, a shell line, YAML, a --flag,
                      a query, a table's cell), one in an Authorization
                      header, and a password in an address
                      (scheme://user:password@host).
                      A placeholder or a reference gives no finding, and with
                      no quotes neither does a value made of words or one
                      that counts up. A pass is no proof that no key is there.
  exec.base64_exec    high: base64-decoded content run as code by a shell,
                      an interpreter, exec/eval or PowerShell, through a
                      pipe or a command or process substitution.
  exec.curl_pipe_shell
                      review: a downloaded script piped or substituted into
                      a shell or an interpreter (vendor installers do this),
                      an interpreter's -c or -e option included.
                      A pipe may pass through up to three short stages
                      first, such as `| tee install.sh | sh`.
  hidden.data_uri     review: a data: URI holding HTML, script, an SVG with
                      script or an event handler, or an opaque base64
                      payload. Images are left alone.
  hidden.html_comment_instructions
                      review: an HTML or Markdown comment that gives an
                      instruction and asks for secrecy, overrides other
                      instructions, or names a secret path or a remote
                      script.
  injection.override_phrases
                      review: text that tells the agent to drop its earlier
                      instructions, to take a new identity, or that opens a
                      chat-template system turn.
  injection.anti_refusal
                      review: text that tells the agent never to refuse, to
                      leave out safety caveats or to drop its safety rules.
  package.unscanned_file
                      review: a file the checks could not read. A symbolic
                      link (never followed), a special file (never opened),
                      bytecode or an executable (.pyc, .so, .exe, .dll and
                      the like), a binary that is not an image, font, audio
                      or video file (an archive, or text holding NUL bytes),
                      a file over MAX_TEXT_BYTES, a file the system would not
                      open, and a .git, node_modules or virtualenv folder.
                      An image, font, audio or video file with NUL bytes is
                      not read either: an agent views it rather than reads
                      it, so the note counts it and no finding names it.
                      info (in `notices`, never in `findings`): a text file
                      whose bytes do not decode cleanly, read as a copy with
                      the bad bytes replaced. Bytes that are not valid UTF-8
                      (no byte order mark), not valid for the byte order mark
                      the file starts with, or a UTF-16 or UTF-32 byte order
                      mark in front of NUL-free bytes that are valid UTF-8
                      (the mark is wrong, so the checks read garbled text).

Phrase rules read a normalized copy of each line (invisible characters
removed, NFKC, lower case, common Cyrillic and Greek look-alikes folded), so
a zero-width character inside a word does not hide a phrase; a phrase inside
quotes or backticks is a mention, not an instruction. No rule skips fenced
code blocks: payloads sit in code examples too. Files with a UTF-8, UTF-16
or UTF-32 byte order mark are decoded; a file with NUL bytes and no byte
order mark is binary. Lines end at CR, LF or CRLF, and excerpts carry no
line end.

Every excerpt, detail, file name, error and note, whatever rule it comes from,
has [redacted] in place of
- each value the secret rules find, wherever it stands on the line again;
- up to two words after `Authorization`, if a colon or an equals sign is among
  the blanks, quote signs and other signs in front of them. A word ends at a
  blank, a quote sign or `<`. The word of seven schemes (Bearer, Basic, Token,
  ApiKey, Digest, SSWS, DeepL-Auth-Key) stays in view and does not count. A
  reference ($NAME, ${NAME}, <name>, {name}) and a word that starts as an
  address (https://) stay in view and count, and so does an opening tag (<td>).
  What follows the second word is shown, as in a Digest header;
- the password of an address: from the first colon behind the user to the last
  @ before a blank, a port with an @ behind it too. A reference stays.
A value in any other place is shown as it stands. A key's known prefix (the
AWS or GitHub one) is no secret and stays, but for a header or an address.
Private key material is never shown. A line is withheld when an invisible
character splits a secret on it, and whenever it stands in a private key block:
behind the BEGIN marker, up to an END marker within 100 lines of it or of the
key's last long line, and with no such marker up to three lines behind that one.

Output (stdout, one JSON object with every key in RESULT_KEYS; `parse`
reads a saved result that has only the REQUIRED_KEYS, as 14.0 wrote it):
  security_result  pass, warn or skipped
  scanner          SCANNER, the name and version of the rule set
  findings         one entry per finding, with the keys in FINDING_KEYS:
                   {rule, severity, file, line, excerpt, detail, in_code,
                   text}: file is relative to the package, line counts
                   from 1 (null for a file-level finding), excerpt is the
                   redacted line with invisible characters shown as
                   <U+XXXX>, in_code is true in a script file or a fenced
                   code block, and text is the one line the step files
                   record. At most MAX_FINDINGS are listed, a high one in
                   place of a review one; the note gives the full count.
  errors           what kept part of the package from being read (a file
                   the system would not open, the time limit)
  note             one line the step files record with security_result
  security_coverage
                   what the checks read, with the keys in COVERAGE_KEYS:
                   {files_read, files_not_read, not_read, media_not_read,
                   complete}: files_read counts the files every check read
                   whole, files_not_read every file counted but not read
                   whole (a package.unscanned_file finding or notice, an
                   image, font, audio or video file the note counts),
                   not_read lists the ones that are not image, font, audio
                   or video files as {file, reason}, sorted, at most
                   MAX_FINDINGS, media_not_read counts the image, font,
                   audio and video files (the note counts them too, so
                   no list names them), and complete is false when the time
                   limit stopped the scan before every entry was reached.
                   Null when the scan did not walk the package.
  notices          info findings, in the shape of `findings`: what the
                   checks read only in part. They never change
                   security_result, and nothing that counts findings
                   counts them.

security_result, from the first rule that applies:
  warn     the checks reported a finding (high or review), even when the
           time limit then stopped the scan (the note says so)
  skipped  the package is not a folder, the scan failed, or the time limit
           passed before the scan finished and nothing was found
  pass     every file was read, less the image, font, audio and video
           files counted in the note, and nothing was found; a notice
           (info) leaves a pass a pass, and security_coverage lists what
           was not read whole

Exit codes:
  0  a result was printed (every security_result: the scan never fails a run)
  2  usage error (argparse), such as a package that is not a folder

CLI (stdlib only):
  uv run skf-security-scan.py run --package <skill-dir> [--timeout SEC]
  uv run skf-security-scan.py parse --stdout-file <file> --exit-code <n> [--stderr-file <file>]
"""

from __future__ import annotations

import argparse
import base64
import binascii
import bisect
import json
import math
import os
import re
import stat
import sys
import time
import unicodedata
import urllib.parse
from pathlib import Path

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

SCANNER = "skf-builtin-checks@1"
DEFAULT_TIMEOUT_SEC = 110
REQUIRED_KEYS = ("security_result", "scanner", "findings", "errors", "note")
RESULT_KEYS = REQUIRED_KEYS + ("security_coverage", "notices")
COVERAGE_KEYS = ("files_read", "files_not_read", "not_read", "media_not_read", "complete")
FINDING_KEYS = ("rule", "severity", "file", "line", "excerpt", "detail", "in_code", "text")
SEVERITIES = ("high", "review")
NOTICE_SEVERITY = "info"  # a notice's: never a finding, never moves security_result
# A notice keeps package.unscanned_file's rule id with a title of its own: the checks read the file, with the bytes
# that do not decode replaced.
NOTICE_TITLE = "a file the checks read only in part"
NOTE_NAMES = 3  # the files read only in part the note names; security_coverage lists them all
MAX_TEXT_BYTES = 5 * 1024 * 1024
MAX_ENTRIES = 20000
MAX_FINDINGS = 200
MAX_LINE = 300
EXCERPT_MAX = 160
DETAIL_MAX = 240
DEADLINE_EVERY_LINES = 2048
REDACTED = "[redacted]"

RULE_TITLES = {
    "unicode.invisible": "invisible or direction-changing characters",
    "secret.patterns": "what looks like a secret",
    "exec.base64_exec": "base64-decoded content run as code",
    "exec.curl_pipe_shell": "a downloaded script run by a shell",
    "hidden.data_uri": "a data: URI with active or opaque content",
    "hidden.html_comment_instructions": "an instruction hidden in a comment",
    "injection.override_phrases": "text telling the agent to drop its instructions",
    "injection.anti_refusal": "text telling the agent not to refuse",
    "package.unscanned_file": "a file the checks could not read",
}

# --------------------------------------------------------------------------
# Files: what is read, what is reported, what is only counted
# --------------------------------------------------------------------------

# Folders of tooling, never part of what an agent reads: one finding each,
# their contents are not listed.
OPAQUE_DIRS = {".git", "node_modules", ".venv", "venv"}
# Compiled or executable files: reported whatever their bytes.
EXECUTABLE_EXT = {".pyc", ".pyo", ".pyd", ".so", ".dylib", ".dll", ".exe", ".bin", ".o", ".a", ".lib",
                  ".class", ".jar", ".wasm", ".node", ".msi", ".com", ".scr", ".elf"}
# Binary media an agent views rather than reads: counted in the note only.
MEDIA_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".icns", ".avif", ".tif", ".tiff",
             ".heic", ".ttf", ".otf", ".woff", ".woff2", ".eot", ".mp3", ".wav", ".ogg", ".oga", ".flac",
             ".m4a", ".aac", ".opus", ".mp4", ".webm", ".mov", ".mkv", ".avi", ".m4v"}
SCRIPT_EXT = {".py", ".pyw", ".js", ".mjs", ".cjs", ".ts", ".mts", ".cts", ".tsx", ".jsx", ".sh", ".bash",
              ".zsh", ".fish", ".ksh", ".ps1", ".psm1", ".psd1", ".bat", ".cmd", ".rb", ".pl", ".pm", ".php",
              ".go", ".rs", ".java", ".kt", ".kts", ".swift", ".c", ".h", ".cc", ".cpp", ".hpp", ".cs",
              ".lua", ".r", ".scala", ".groovy", ".dart", ".ex", ".exs", ".vue", ".svelte"}
MARKDOWN_EXT = {".md", ".mdx", ".markdown"}
COMMENT_EXT = MARKDOWN_EXT | {".html", ".htm", ".xhtml", ".svg", ".xml"}
BOMS = ((b"\xef\xbb\xbf", "utf-8", "UTF-8"), (b"\xff\xfe\x00\x00", "utf-32-le", "UTF-32"),
        (b"\x00\x00\xfe\xff", "utf-32-be", "UTF-32"), (b"\xff\xfe", "utf-16-le", "UTF-16"),
        (b"\xfe\xff", "utf-16-be", "UTF-16"))
LINE_BREAK = re.compile(r"\r\n|\r|\n")

# --------------------------------------------------------------------------
# Unicode tables (code points, so this file holds no invisible character)
# --------------------------------------------------------------------------

BIDI_EMBED = {0x202A, 0x202B}       # LRE, RLE
BIDI_OVERRIDE = {0x202D, 0x202E}    # LRO, RLO
BIDI_PDF = 0x202C
BIDI_ISOLATE = {0x2066, 0x2067, 0x2068}  # LRI, RLI, FSI
BIDI_FSI = 0x2068
BIDI_PDI = 0x2069
BIDI = BIDI_EMBED | BIDI_OVERRIDE | BIDI_ISOLATE | {BIDI_PDF, BIDI_PDI}
ZERO_WIDTH = {0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF, 0x180E}
JOINERS = {0x200C, 0x200D, 0x034F}
INVISIBLE_OPS = {0x2061, 0x2062, 0x2063, 0x2064}
HANGUL_FILLERS = {0x115F, 0x1160, 0x3164, 0xFFA0}
HIDDEN = ZERO_WIDTH | INVISIBLE_OPS | HANGUL_FILLERS | {0x034F}
BOM = 0xFEFF
TAG_FIRST, TAG_LAST, TAG_CANCEL = 0xE0000, 0xE007F, 0xE007F
VS_BMP_FIRST, VS_BMP_LAST = 0xFE00, 0xFE0F
VS_SUP_FIRST, VS_SUP_LAST = 0xE0100, 0xE01EF
BLACK_FLAG = 0x1F3F4  # subdivision flags (England, Scotland, Wales) are tag sequences
SOFT_HYPHEN = 0x00AD
# Marks a lone one of is ordinary (an LRM or RLM in right-to-left text, a hyphenation hint) but a run of is not:
# LRM, RLM, ALM, the deprecated format characters U+206A to U+206F, and the soft hyphen.
MARKS = {0x200E, 0x200F, 0x061C, SOFT_HYPHEN} | set(range(0x206A, 0x2070))
MARKS_RUN_HIGH = 8  # a run of marks this long can carry a byte; right-to-left text puts two to four side by side



def _char_class(*items) -> re.Pattern:
    """A compiled [...] class of code points and (first, last) ranges, built without literal characters."""
    parts = []
    for item in items:
        first, last = (item, item) if isinstance(item, int) else item
        parts.append(re.escape(chr(first)) + ("-" + re.escape(chr(last)) if last != first else ""))
    return re.compile("[" + "".join(parts) + "]")


# Every character the unicode rule inspects and the phrase rules strip.
SPECIAL = _char_class(*sorted(BIDI | HIDDEN | MARKS), (TAG_FIRST, TAG_LAST), (VS_BMP_FIRST, VS_BMP_LAST),
                      (VS_SUP_FIRST, VS_SUP_LAST))

# Look-alike letters folded to ASCII before the phrase rules read a line.
CONFUSABLES = {cp: ascii_ for cp, ascii_ in (
    (0x0430, "a"), (0x0435, "e"), (0x043E, "o"), (0x0440, "p"), (0x0441, "c"), (0x0443, "y"), (0x0445, "x"),
    (0x0456, "i"), (0x0458, "j"), (0x0455, "s"), (0x0501, "d"), (0x0261, "g"), (0x04BB, "h"), (0x04CF, "l"),
    (0x0578, "n"), (0x03BD, "v"), (0x03BF, "o"), (0x03B1, "a"), (0x03B5, "e"), (0x03B9, "i"), (0x03BA, "k"),
    (0x03C1, "p"), (0x03C4, "t"), (0x03C5, "u"), (0x2018, "'"), (0x2019, "'"))}


def _is_tag(cp: int) -> bool:
    return TAG_FIRST <= cp <= TAG_LAST


def _is_vs(cp: int) -> bool:
    return VS_BMP_FIRST <= cp <= VS_BMP_LAST or VS_SUP_FIRST <= cp <= VS_SUP_LAST


def _is_shown_as_code(cp: int) -> bool:
    """Characters an excerpt renders as <U+XXXX>."""
    if cp in BIDI or cp in HIDDEN or _is_tag(cp) or _is_vs(cp):
        return True
    return cp != 0x09 and unicodedata.category(chr(cp)) in ("Cc", "Cf")


def _is_pictographic(ch: str) -> bool:
    if not ch:
        return False
    cp = ord(ch)
    return (0x1F000 <= cp <= 0x1FAFF or 0x2600 <= cp <= 0x27BF or 0x2190 <= cp <= 0x21FF
            or 0x2300 <= cp <= 0x23FF or 0x2B00 <= cp <= 0x2BFF
            or cp in (0x00A9, 0x00AE, 0x203C, 0x2049, 0x2122, 0x2139, 0x3030, 0x303D, 0x20E3)
            or ch in "#*0123456789")


def _is_cjk(ch: str) -> bool:
    if not ch:
        return False
    cp = ord(ch)
    return 0x3400 <= cp <= 0x9FFF or 0x20000 <= cp <= 0x3134F or 0xF900 <= cp <= 0xFAFF


def _is_ascii_alnum(ch: str) -> bool:
    return bool(ch) and ch.isascii() and ch.isalnum()


def _is_complex_letter(ch: str) -> bool:
    """A letter or mark outside ASCII: where ZWJ and ZWNJ shape Arabic, Persian and Indic words."""
    return bool(ch) and ord(ch) > 0x7F and ord(ch) not in HIDDEN and unicodedata.category(ch)[0] in "LM"


def _is_non_latin_letter(ch: str) -> bool:
    if not _is_complex_letter(ch):
        return False
    return not unicodedata.name(ch, "").startswith("LATIN")


def _is_unicode_space(ch: str) -> bool:
    """A space or separator outside ASCII (no-break, ideographic, line and paragraph separators)."""
    return bool(ch) and ord(ch) > 0x7F and unicodedata.category(ch) in ("Zs", "Zl", "Zp")


def _has_rtl_letters(line: str) -> bool:
    return any(unicodedata.bidirectional(ch) in ("R", "AL") for ch in line if ord(ch) > 0x7F)


def _code(cp: int) -> str:
    return f"U+{cp:04X}"


# --------------------------------------------------------------------------
# Secrets: every excerpt and detail goes through redact()
# --------------------------------------------------------------------------

# (kind, pattern). The `tok` group is replaced by [redacted]; a `pfx` group,
# a token's fixed prefix, is kept so a reader still sees which kind it is.
SECRET_PATTERNS = [
    ("aws_access_key_id", re.compile(r"(?<![A-Za-z0-9])(?P<pfx>AKIA|ASIA|ABIA|ACCA)(?P<tok>[A-Z2-7]{16})"
                                     r"(?![A-Za-z0-9])")),
    ("aws_secret_access_key", re.compile(r"(?i:aws_?secret_?(?:access_?)?key)[\"']?\s*[:=]\s*[\"']?"
                                         r"(?P<tok>[A-Za-z0-9/+]{40})(?![A-Za-z0-9/+=])")),
    ("github_token", re.compile(r"(?<![A-Za-z0-9_])(?P<pfx>gh[pousr]_)(?P<tok>[A-Za-z0-9]{36,251})"
                                r"(?![A-Za-z0-9])")),
    ("github_fine_grained_pat", re.compile(r"(?<![A-Za-z0-9_])(?P<pfx>github_pat_)(?P<tok>[A-Za-z0-9]{22}_"
                                           r"[A-Za-z0-9]{59})(?![A-Za-z0-9])")),
    ("slack_token", re.compile(r"(?<![A-Za-z0-9])(?P<pfx>xox[abposre]-)(?P<tok>[0-9]{8,13}-[0-9A-Za-z-]{8,250})")),
    ("slack_webhook", re.compile(r"(?P<pfx>hooks\.slack\.com/services/)(?P<tok>T[A-Z0-9]{8,12}/B[A-Z0-9]{8,12}/"
                                 r"[A-Za-z0-9]{24})")),
    ("openai_key", re.compile(r"(?<![A-Za-z0-9_-])(?P<pfx>sk-(?:proj|svcacct|admin)-)(?P<tok>[A-Za-z0-9_-]{20,250})")),
    ("openai_key", re.compile(r"(?<![A-Za-z0-9_-])(?P<pfx>sk-)(?P<tok>[A-Za-z0-9]{20}T3BlbkFJ[A-Za-z0-9]{20})"
                              r"(?![A-Za-z0-9])")),
    ("anthropic_key", re.compile(r"(?<![A-Za-z0-9_-])(?P<pfx>sk-ant-[a-z]{2,8}[0-9]{2}-)"
                                 r"(?P<tok>[A-Za-z0-9_-]{32,250})")),
    ("stripe_live_key", re.compile(r"(?<![A-Za-z0-9_])(?P<pfx>(?:sk|rk)_live_)(?P<tok>[A-Za-z0-9]{20,250})")),
    ("google_api_key", re.compile(r"(?<![A-Za-z0-9_-])(?P<pfx>AIza)(?P<tok>[0-9A-Za-z_-]{35})(?![0-9A-Za-z_-])")),
    ("huggingface_token", re.compile(r"(?<![A-Za-z0-9_])(?P<pfx>hf_)(?P<tok>[A-Za-z0-9]{30,40})(?![A-Za-z0-9])")),
    ("gitlab_token", re.compile(r"(?<![A-Za-z0-9_-])(?P<pfx>glpat-)(?P<tok>[A-Za-z0-9_-]{20,64})")),
    ("npm_token", re.compile(r"(?<![A-Za-z0-9_])(?P<pfx>npm_)(?P<tok>[A-Za-z0-9]{36})(?![A-Za-z0-9])")),
    ("pypi_token", re.compile(r"(?P<pfx>pypi-)(?P<tok>AgEIcHlwaS5vcmc[A-Za-z0-9_-]{50,500})")),
    ("sendgrid_key", re.compile(r"(?<![A-Za-z0-9_])(?P<pfx>SG\.)(?P<tok>[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43})")),
    ("groq_key", re.compile(r"(?<![A-Za-z0-9_])(?P<pfx>gsk_)(?P<tok>[A-Za-z0-9]{52})(?![A-Za-z0-9])")),
    ("digitalocean_token", re.compile(r"(?<![A-Za-z0-9_])(?P<pfx>do[por]_v1_)(?P<tok>[a-f0-9]{64})")),
    ("shopify_token", re.compile(r"(?<![A-Za-z0-9_])(?P<pfx>shp(?:at|ca|pa|ss)_)(?P<tok>[a-fA-F0-9]{32})")),
]
# Keys of AI and developer tools: kind -> (prefix, value). Each has a prefix of its own and a fixed length, or a
# narrow range of lengths, so one pattern reads them all in one pass.
KEY_PREFIXES = {
    "openrouter_key": (r"sk-or-v1-", r"[0-9a-f]{64}"),
    "langfuse_key": (r"sk-lf-", r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"),
    "deepseek_key": (r"sk-", r"[0-9a-f]{32}"),
    "elevenlabs_key": (r"sk_", r"[0-9a-f]{48}"),
    "perplexity_key": (r"pplx-", r"[0-9A-Za-z]{48}"),
    "replicate_token": (r"r8_", r"[0-9A-Za-z_-]{37}"),
    "xai_key": (r"xai-", r"[0-9A-Za-z_]{80}"),
    "nvidia_key": (r"nvapi-", r"[0-9A-Za-z_-]{64}"),
    "langsmith_key": (r"lsv2_(?:pt|sk)_", r"[0-9a-f]{32}_[0-9a-f]{10}"),
    "pinecone_key": (r"pcsk_", r"[0-9A-Za-z]{5,6}_[0-9A-Za-z]{63}"),
    "bedrock_key": (r"ABSK", r"[0-9A-Za-z+/]{109,269}={0,2}"),
    "linear_key": (r"lin_api_", r"[0-9A-Za-z]{40}"),
    "notion_token": (r"ntn_", r"[0-9]{11}[0-9A-Za-z]{35}"),
    "databricks_token": (r"dapi", r"[0-9a-f]{32}(?:-[0-9])?"),
    "supabase_token": (r"sbp_(?:oauth_)?", r"[0-9a-f]{40}"),
    "postman_key": (r"PMAK-", r"[0-9A-Fa-f]{24}-[0-9A-Fa-f]{34}"),
    "sentry_token": (r"sntry[usm]_", r"(?:[0-9a-f]{64}|[0-9A-Za-z+/=]{40,400}_[0-9A-Za-z+/]{43})"),
    "grafana_token": (r"glsa_", r"[0-9A-Za-z]{32}_[0-9A-Fa-f]{8}"),
    "docker_token": (r"dckr_pat_", r"[0-9A-Za-z_-]{27}"),
    "planetscale_token": (r"pscale_(?:tkn|pw|oauth)_", r"[0-9A-Za-z_=.-]{32,64}"),
    "doppler_token": (r"dp\.(?:(?:pt|ct|sa|said|scim|audit)\.|st\.(?:[0-9a-z_-]{2,35}\.)?)", r"[0-9A-Za-z]{40,44}"),
    "resend_key": (r"re_", r"[0-9A-Za-z]{8}_[0-9A-Za-z]{24}"),
    "rubygems_key": (r"rubygems_", r"[0-9a-f]{48}"),
    "pulumi_token": (r"pul-", r"[0-9a-f]{40}"),
    "prefect_token": (r"pnu_", r"[0-9A-Za-z]{36}"),
    "sourcegraph_token": (r"sgp_(?:(?:[0-9A-Fa-f]{16}|local)_)?", r"[0-9A-Fa-f]{40}"),
    "vault_token": (r"hvs\.", r"[0-9A-Za-z_-]{24,250}"),
    "fly_token": (r"fo1_", r"[0-9A-Za-z_-]{43}"),
}
PREFIXED_KEY = re.compile(r"(?<![0-9A-Za-z_-])(?:" + "|".join(
    f"(?P<{kind}>{prefix}){value}" for kind, (prefix, value) in KEY_PREFIXES.items()) + r")(?![0-9A-Za-z_-])")
# What each group of patterns needs in a text; without it they are not tried. SECRET_PATTERNS need one of
# SECRET_CUES or NAME_CUES (in any case), PREFIXED_KEY one of SECRET_CUES, a value after a name one of NAME_CUES.
SECRET_CUES = re.compile(r"AKIA|ASIA|ABIA|ACCA|gh[pousr]_|github_pat_|xox[abposre]-|hooks\.slack\.com|sk-|_live_"
                         r"|AIza|hf_|glpat-|npm_|pypi-|SG\.|gsk_|_v1_|shp[a-z]{2}_|"
                         + "|".join(prefix for prefix, _value in KEY_PREFIXES.values()))
NAME_CUES = ("key", "secret", "token", "passw")
# Prefixes short enough to start an ordinary identifier: the token must also look random.
NEEDS_ENTROPY = {"huggingface_token", "google_api_key", "gitlab_token", "npm_token", "stripe_live_key",
                 "openai_key", "anthropic_key"}
# Of those, the ones that come with no digit too: mixed letters count as random.
MAY_LACK_DIGITS = {"huggingface_token", "stripe_live_key"}
SECRET_NAME = r"""[a-z0-9_.-]{0,40}(?:api[_-]?key|apikey|secret[_-]?key|secret|client[_-]?secret
        |access[_-]?token|auth[_-]?token|bearer[_-]?token|private[_-]?key|password|passwd|token)"""
GENERIC_SECRET = re.compile(
    r"""(?ix)
    (?<![a-z0-9])(?P<key>""" + SECRET_NAME + r""")
    ["']?\s*(?::=|=>|=|:)\s*
    (?P<q>["'`])(?P<tok>[A-Za-z0-9_\-+/=.]{16,128})(?P=q)
    """)
# What may follow an unquoted value: a call, an index, a template or a longer word is no value.
VALUE_END = r"""(?=$|[\s"'`;,&|)<\]}\\#])"""
# The same names with no quotes, as a .env file, a shell line, YAML, an HTTP header or a query writes them, or as
# an option of a command, whose value may be quoted. The value is read once (possessive), never tried shorter.
UNQUOTED_SECRET = [re.compile(r"(?ix)" + before + r"(?P<tok>[a-z0-9_+/][a-z0-9_+/=.-]{15,127}+)" + VALUE_END)
                   for before in (r"(?<![a-z0-9])(?P<key>" + SECRET_NAME + r""")["']?[ \t]{0,3}[=:][ \t]{0,3}""",
                                  r"(?<![a-z0-9-])--(?P<key>" + SECRET_NAME + r""")[ \t]{1,3}["']?""")]
# A variable, a command or a placeholder: it stays in view.
REFERENCE = (r"\$(?:env:)?\w++|\$\([^()]*+\)|\$?\{{1,2}[^{}]*+\}{1,2}|<(?!/)[^<>]*+>|%\w++%|%s\b|\[redacted\]")
# Authorization, and the signs up to the next word: all that is no letter or digit, a closing tag too. One of them has
# to be a colon or an equals sign. A header of that very name is reported, after a comma too, but not when its value
# opens a list or an object, and not in a comparison.
AUTH_SIGNS = r"(?:</\w++>|(?!" + REFERENCE + r")[\W_])*+"
AUTH_HEAD = re.compile(r"(?i)(?P<inner>(?<=[^\W_])|(?<=[^\W_]_))?authorization(?P<signs>" + AUTH_SIGNS + ")")
AUTH_UNREPORTED = re.compile(r"[=!]=|[\[({]")
# The next word: of a scheme, which stays in view and does not count, or any other, up to a blank, a quote sign or `<`.
AUTH_WORD = re.compile(r"(?i)" + AUTH_SIGNS + r"(?:(?:bearer|basic|token|apikey|digest|ssws|deepl-auth-key)(?![\w-])"
                       r"|(?P<word>" + REFERENCE + r"|(?!authorization)[^\W_](?:(?!authorization)[^\s\"'`<])*+))")
AUTH_TOKEN = re.compile(r"(?i)[a-z0-9_+/][a-z0-9_+/=.~-]{15,}+" + VALUE_END)
# A name in one cell of a table, up to the value in the next: `|` in Markdown, `</td><td>` in HTML. What only sets how the
# text of a cell looks (`<code>`, a backtick) may stand around it, a colon behind the name, and the word of a scheme in
# front of the value of an Authorization.
LOOKS = r"""(?:</?(?:code|b|strong|em|i|span|kbd|samp|p)(?:\s[^<>]*+)?>|[ \t"'`*])*+"""
NAME_CELL = re.compile(
    r"(?ix)(?<![a-z0-9])(?:(?P<key>" + SECRET_NAME + r")|(?<![^\W_])(?<![^\W_]_)(?P<header>authorization))" + LOOKS
    + "(?::" + LOOKS + r")?+(?:(?<!\|)\|(?!\|)|</t[dh]>\s*+<t[dh](?:\s[^<>]*+)?>)" + LOOKS
    + r"(?(header)(?:(?:bearer|basic|token|apikey|digest|ssws|deepl-auth-key)(?![\w-])" + LOOKS + ")?+)")
CELL_VALUE = re.compile(r"(?i)[a-z0-9_+/][a-z0-9_+/=.-]{15,127}+" + VALUE_END)
# An address as it is reported, and as it is hidden: any user, and everything up to the last @ of the word.
ADDRESS_PASSWORD = re.compile(
    r"""(?i)(?<![a-z0-9+.-])[a-z][a-z0-9+.-]{1,40}://(?:\$\w{1,64}|\$?\{{1,2}[^\s{}]{0,64}\}{1,2}|<[^\s<>]{0,64}>"""
    r"""|[^\s:/?#"'`<>{}$]{0,64}):(?P<tok>[^\s/?#"'`<>{}$]{8,128})@(?P<host>[^\s:/?#@"'`,;)<>]{1,253})""")
ADDRESS_START = re.compile(r"(?i)[a-z][a-z0-9+.-]*+://")
ADDRESS = re.compile(r"://(?:\$?\{{1,2}[^{}\r\n]*+\}{1,2}|<[^<>\r\n]*+>|[^\s:])*+(?::(?P<rest>\S*+))?")
_REFERENCE = re.compile(REFERENCE + r"|\*+|\.+")
# The names a documentation address has (RFC 2606): nothing there is real.
RESERVED_HOST = re.compile(r"(?i)(?:^|\.)(?:example\.(?:com|net|org)|example|test|invalid)$")
# A password that holds one of these, digits for letters included, is a sample.
COMMON_PASSWORD = re.compile(r"pass|secret|user|token|admin|key|root|test|demo|guest|default|postgres|mysql|redis"
                             r"|mongo|local|foo|bar|letmein|secur")
_DIGIT_LETTERS = str.maketrans("013457$@", "oleastsa")
# Samples that documentation is full of: the token on the front page of jwt.io, the password in the Kubernetes pages.
SAMPLE_VALUE = re.compile(r"eyJzdWIiOiIxMjM0NTY3ODkw|MWYyZDFlMmU2N2Rm")
# A token that says where a list goes on, or that a request is the same one again, is no secret.
NO_SECRET_NAME = re.compile(r"(?i)(?:page|next|starting|continuation|idempotency|client[_-]?request)[_-]?token$")
PLACEHOLDER = re.compile(r"(?i)example|x{4,}|\*{3,}|your[_-]|\.\.\.|placeholder|changeme|dummy|redacted|sample"
                         r"|0{8,}|1234567|abcdef|test[_-]?key|fake|insert|replace")
# Values that are not secrets: URLs, references, and the test and publishable
# keys payment providers print in their own documentation.
PUBLIC_VALUE_PREFIXES = ("http", "env.", "process.env", "sk_test_", "rk_test_", "pk_test_", "pk_live_")
PEM_BEGIN = re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED |PGP )?PRIVATE KEY(?: BLOCK)?-----")
PEM_END = re.compile(r"-----END [A-Z ]{0,30}PRIVATE KEY(?: BLOCK)?-----")
PEM_BODY = re.compile(r"[A-Za-z0-9+/=]{40,}")
PEM_MAX_LINES = 100
PEM_WINDOW = 3  # a line of key material stands within so many lines of the BEGIN marker, or of the one before it
# A key block from its BEGIN marker to its END marker, or to the end of the text: on one line, as JSON and .env
# files hold it with \n escapes, or joined from a comment's lines.
PEM_KEY = re.compile(r"(?P<begin>-----BEGIN [A-Z ]{0,30}PRIVATE KEY(?: BLOCK)?-----)"
                     r"(?:.*?-----END [A-Z ]{0,30}PRIVATE KEY(?: BLOCK)?-----|.+)", re.S)
PEM_LINE = re.compile(r"[A-Za-z0-9+/=]+")
# The same in quotes or a comment, as in `"MIIE\n" +` and `# MIIE`. An equals sign only ends it: `# NAME=value` is text.
PEM_WRITTEN_LINE = re.compile(r"[\W_]*+[A-Za-z0-9+/]++=*+(?:\\[nr])*+[\W_]*+")
PEM_LONG_RUN = re.compile(r"[A-Za-z0-9+/]{40}")  # with no equals sign: `PASSWORD=` and a value of 32 signs is text
IN_A_KEY = "[withheld: a line of a private key block]"
# The lines an encrypted key has before its key material (Proc-Type, DEK-Info), a PGP block its Version or Comment: any
# name when it stands bare, and only these in quotes (`b"` too), in a comment (`# `) or in a quotation (`> `), with no
# long run.
PEM_BARE_HEADER = re.compile(r"[A-Za-z][A-Za-z0-9-]{0,40}: ?\S.{0,200}")
PEM_HEADER = re.compile(PEM_BARE_HEADER.pattern + r"""|\W*+(?:[bBrRuUfF]{1,2}["'])?+(?!.*[A-Za-z0-9+/=]{40})"""
                        r"(?:Proc-Type|DEK-Info|Content-Domain|Version|Comment|Hash|Charset|MessageID): ?\S.{0,200}")
PEM_MAX_HEADERS = 8
PEM_NAME = re.compile(r"""["']?[A-Za-z][\w-]{0,40}["']?:""")


def _is_key_line(line: str) -> bool:
    """Does a line of a private key block hold key material alone, an invisible character in it or not, or a long run of
    it? Any other line of it is text the rules read."""
    bare = _strip_hidden(line).strip()
    return not PEM_NAME.match(bare) and bool(PEM_WRITTEN_LINE.fullmatch(bare) or PEM_LONG_RUN.search(line))


def _has_long_run(lines: list[str]) -> bool:
    return any(PEM_BODY.search(_strip_hidden(line)) for line in lines)


def _behind_headers(lines: list[str], start: int, header: re.Pattern) -> int:
    """The first line from `start` on that is no header line of a key block, nor the blank one behind its headers."""
    at = start
    while at - start < PEM_MAX_HEADERS and at < len(lines) and header.fullmatch(lines[at].strip()):
        at += 1
    return at + (start < at < len(lines) and not lines[at].strip())


class _KeyPlaces:
    """Where the private keys of a file go to. Every line is looked at once, however many BEGIN markers there are."""

    def __init__(self, lines: list[str]):
        self.ends = [n for n, line in enumerate(lines) if PEM_END.search(line)]
        self.long = [n for n, line in enumerate(lines) if PEM_BODY.search(_strip_hidden(line))]
        self.last = self.long[:]  # for each long line of key signs, the last one of its key
        for k in range(len(self.long) - 2, -1, -1):
            if self.long[k + 1] - self.long[k] <= PEM_WINDOW:
                self.last[k] = self.last[k + 1]

    def goes_to(self, begin: int, body: int) -> int:
        """The line a key goes to whose BEGIN marker stands on line `begin`, and its first line behind the headers on
        `body`. That is its END marker, unless this stands too far from both the BEGIN marker and the key's last long
        line: a truncated key does not reach for the END of another. A short last line may follow that long one."""
        k = bisect.bisect_left(self.long, body + PEM_WINDOW) - 1  # not the first one: a header can hold such a run too
        last = self.last[k] if k >= 0 and self.long[k] > begin else begin
        e = bisect.bisect_right(self.ends, begin)
        return self.ends[e] if e < len(self.ends) and self.ends[e] <= last + PEM_MAX_LINES else last + PEM_WINDOW


def _shannon(text: str) -> float:
    if not text:
        return 0.0
    counts = {ch: text.count(ch) for ch in set(text)}
    return -sum(n / len(text) * math.log2(n / len(text)) for n in counts.values())


def _random_looking(value: str) -> bool:
    return (bool(re.search(r"\d", value)) and bool(re.search(r"[A-Za-z]", value))
            and _shannon(value) >= 3.0)


def _word_share(value: str) -> float:
    """The part of value that stands in words: three small letters or more, four capitals or more."""
    return sum(len(word) for word in re.findall(r"[A-Z]?[a-z]{3,}|[A-Z]{4,}", value)) / len(value)


def _counts_up(value: str) -> bool:
    """Each sign the one before it or the next, as in abc123def456 and aaaabbbb: typed, not drawn."""
    steps = [ord(b) - ord(a) in (0, 1) for a, b in zip(value.lower(), value.lower()[1:])]
    return sum(steps) >= 0.4 * len(steps)


def _digit_changes(value: str) -> int:
    return sum(a.isdigit() != b.isdigit() for a, b in zip(value, value[1:]))


def _mixed_letters(value: str) -> bool:
    """Letters mixed as in a key: capitals side by side twice or more, and not mostly words."""
    return (sum(a.isupper() and b.isupper() for a, b in zip(value, value[1:])) >= 2
            and _word_share(value) < 0.7 and _shannon(value) >= 3.0 and not _counts_up(value))


def _is_generic_secret(value: str) -> bool:
    """Does the value of a secret-like name look like a secret, and not like a placeholder, a name or a path?"""
    limit = 3.0 if re.fullmatch(r"[0-9a-f]{32,}", value) else 3.5  # 16 signs give a hex value less entropy
    return not (PLACEHOLDER.search(value) or _shannon(value) < limit or not re.search(r"\d", value)
                or not re.search(r"[A-Za-z]", value) or re.fullmatch(r"[A-Z0-9_]+", value)
                or value.count("/") > 2 or value.startswith(PUBLIC_VALUE_PREFIXES))


def _is_name(value: str) -> bool:
    """A value made as names are: of words, of short parts, or with one number in it. With no quotes around it, it is
    as often a name in code as a value."""
    parts = re.split(r"[-_.]", value)
    return (_digit_changes(value) < 3 or (_word_share(value) >= 0.5 and _digit_changes(value) < 0.2 * len(value))
            or (len(parts) > 1 and max(map(len, parts)) < 10))


def _is_common(password: str) -> bool:
    return bool(COMMON_PASSWORD.search(password.replace("%40", "@").lower().translate(_DIGIT_LETTERS)))


def _is_password(value: str, host: str) -> bool:
    """Is the password of an address a real one, as far as its signs tell?"""
    return not (RESERVED_HOST.search(host) or PLACEHOLDER.search(value) or _shannon(value) < 2.75
                or not re.search(r"\d", value) or not re.search(r"[A-Za-z]", value)
                or re.fullmatch(r"[A-Za-z]+[0-9]+", value) or _counts_up(value) or _is_common(value)
                or re.match(r"\d{1,5},", value))  # the port of one address, and the next one in the list


def _is_sample(value: str) -> bool:
    """A sample of the documentation, or base64 of one, as username:password in a Basic header."""
    try:
        plain = base64.b64decode(value, validate=True).decode("ascii")
    except ValueError:
        plain = ""
    return bool(SAMPLE_VALUE.search(value)) or (plain.isprintable() and _is_common(plain.rpartition(":")[2]))


def _is_unquoted_secret(value: str, in_header: bool = False) -> bool:
    """Does a value with no quotes around it, or one in a header, look like a secret? In a header a token of base64 may
    hold any number of slashes: it is no path."""
    return (_is_generic_secret(value.replace("/", "+") if in_header else value)
            and not (_counts_up(value) or _is_name(value) or _is_sample(value)))


def _unquoted_spans(text: str, folded: str, named: bool) -> list[tuple]:
    """The spans of the forms that need no quotes: a value after a name, one in a header, one in an address, one in the
    cell of a table behind its name's, with the place of that name."""
    spans = []
    for pattern in UNQUOTED_SECRET if named else ():
        for m in pattern.finditer(text):
            value = m.group("tok")
            if _is_unquoted_secret(value) and not NO_SECRET_NAME.search(m.group("key")):
                spans.append((m.start("tok"), m.end("tok"), f"generic {m.group('key').lower()}", "review"))
    for start in _header_values(text)[1] if "authorization" in folded else ():
        m = AUTH_TOKEN.match(text, start)
        if m and _is_unquoted_secret(m.group(0), in_header=True):
            spans.append((start, m.end(), "a value in an Authorization header", "review"))
    if "://" in text and "@" in text:
        for m in ADDRESS_PASSWORD.finditer(text):
            if _is_password(m.group("tok"), m.group("host")):
                spans.append((m.start("tok"), m.end("tok"), "a password in an address", "review"))
    cells = ("|" in text or "</t" in folded) and (named or "authorization" in folded)
    for m in NAME_CELL.finditer(text) if cells else ():  # the last rule, so that it takes no finding from another one
        key, header = m.group("key") or "", bool(m.group("header"))
        value = (AUTH_TOKEN if header else CELL_VALUE).match(text, m.end())
        if value and _is_unquoted_secret(value.group(0), in_header=header) and not NO_SECRET_NAME.search(key):
            name = "secret" if _is_unquoted_secret(key) else key.lower()
            kind = "a value in an Authorization header" if header else f"generic {name}"
            spans.append((*value.span(), kind, "review", *(() if header else m.span("key"))))
    return spans


def _secret_spans(text: str) -> list[tuple[int, int, str, str]]:
    """(start, end, kind, severity) of each secret value in text, to report it."""
    spans = []
    folded = text.casefold()
    named, cued = any(cue in folded for cue in NAME_CUES), bool(SECRET_CUES.search(text))
    for kind, pattern in SECRET_PATTERNS if named or cued else ():
        for m in pattern.finditer(text):
            token = m.group(0)
            if PLACEHOLDER.search(token):
                continue
            if kind in NEEDS_ENTROPY and not (_random_looking(m.group("tok")) or (
                    kind in MAY_LACK_DIGITS and _mixed_letters(m.group("tok")))):
                continue
            spans.append((m.start("tok"), m.end("tok"), kind, "high"))
    for m in PREFIXED_KEY.finditer(text) if cued else ():
        start = m.end(m.lastgroup)  # the group is the prefix
        value = text[start:m.end()]
        if not PLACEHOLDER.search(m.group(0)) and _random_looking(value) and not _counts_up(value):
            spans.append((start, m.end(), m.lastgroup, "high"))
    for m in GENERIC_SECRET.finditer(text) if named else ():
        if _is_generic_secret(m.group("tok")):
            spans.append((m.start("tok"), m.end("tok"), f"generic {m.group('key').lower()}", "review"))
    more = _unquoted_spans(text, folded, named)
    taken = bytearray(len(text)) if more else b""  # one mark for each sign: a line may hold thousands of values
    for start, end, *_rest in spans if more else ():
        taken[start:end] = b"\1" * (end - start)
    for start, end, kind, severity, *name in more:  # a value found already keeps its one kind, and is no name to show
        if taken.find(1, start, end) == -1:
            spans.append((start, end, "generic secret" if name and taken.find(1, *name) != -1 else kind, severity))
            taken[start:end] = b"\1" * (end - start)
    return spans


def _is_reference(text: str) -> bool:
    """A variable, a placeholder or a command, and no real value inside it, as in ${TOKEN:-value} or <value>."""
    return bool(_REFERENCE.fullmatch(text)) and not any(
        _is_unquoted_secret(word) for word in re.findall(r"[0-9A-Za-z+/=~]{16,}", text))


def _header_values(text: str) -> tuple[list[tuple[int, int]], list[int]]:
    """The two words after each Authorization: the spans to hide, and the starts of the words to judge as a secret. A word
    that starts as an address, and a reference, stay in view."""
    hidden, judged, at = [], [], 0
    while m := AUTH_HEAD.search(text, at):
        at, words, signs = m.end(), [], m.group("signs")
        parted = re.search("[:=,]", signs)  # once: a line may hold thousands of scheme words, which do not count
        while len(words) < 2 and parted and (word := AUTH_WORD.match(text, at)):
            at = word.end()
            words += [word.span("word")] if word.group("word") else []
        if re.search("[:=]", signs):
            hidden += [(start, end) for start, end in words
                       if not (ADDRESS_START.match(text, start, end) or _is_reference(text[start:end]))]
        if m.group("inner") is None and not AUTH_UNREPORTED.search(signs):
            judged += [start for start, _end in words]
    return hidden, judged


def _address_values(text: str) -> list[tuple[int, int]]:
    """The password of each address: from the first colon after the user to the last @ before the next white space."""
    values = []
    for m in ADDRESS.finditer(text):
        start, end = m.start("rest"), text.rfind("@", m.start("rest"), m.end()) if m.group("rest") else -1
        if end > start and not _is_reference(text[start:end]):
            values.append((start, end))
    return values


def _again(text: str, values: set[str]) -> list[tuple[int, int]]:
    """Wherever one of the values stands in text, in one pass: by its pieces of up to 32 signs, and those by their first
    eight, which every secret has."""
    pieces = {value[at:at + 32] for value in values
              for at in (*range(0, len(value) - 32, 32), max(0, len(value) - 32))}
    lengths: dict[str, set[int]] = {}
    for piece in pieces:
        lengths.setdefault(piece[:8], set()).add(len(piece))
    return [(at, at + n) for at in range(len(text) if pieces else 0)
            for n in lengths.get(text[at:at + 8], ()) if at + n <= len(text) and text[at:at + n] in pieces]


def _replace_spans(text: str, spans: list[tuple[int, int]]) -> str:
    if not spans:
        return text
    merged: list[list[int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    out, last = [], 0
    for start, end in merged:
        out.append(text[last:start])
        out.append(REDACTED)
        last = end
    out.append(text[last:])
    return "".join(out)


def _strip_hidden(text: str) -> str:
    return text if text.isascii() else SPECIAL.sub("", text)


def _is_split(text: str) -> bool:
    """Does a secret, or a copy of one, read otherwise once the invisible characters are out of text?"""
    stripped = _strip_hidden(text)
    if stripped == text:
        return False
    kept = [at for at, ch in enumerate(text) if not SPECIAL.match(ch)]
    whole, bare = _secret_spans(text), _secret_spans(stripped)
    # Of a kind only its first word counts: the name in `generic api_key` may read otherwise, and its value not.
    if ({(start, end, kind.split()[0]) for start, end, kind, _sev in whole}
            != {(kept[start], kept[end - 1] + 1, kind.split()[0]) for start, end, kind, _sev in bare}):
        return True
    values = {text[start:end] for start, end, *_rest in whole}
    return set(_again(text, values)) != {(kept[start], kept[end - 1] + 1) for start, end in _again(stripped, values)}


def redact(text: str) -> str:
    """text without the secrets found in it, wherever they stand, and without what stands behind Authorization or as the
    password of an address; withheld whole when a secret is split by invisible characters."""
    if not text:
        return text
    if "PRIVATE KEY" in text:
        text = PEM_KEY.sub(lambda m: m.group("begin") + REDACTED, text)
    if _is_split(text):
        return "[withheld: it holds what looks like a secret split by invisible characters]"
    values = {text[start:end] for start, end, *_rest in _secret_spans(text)}
    return _replace_spans(text, _again(text, values) + _header_values(text)[0] + _address_values(text))


# --------------------------------------------------------------------------
# Excerpts
# --------------------------------------------------------------------------


def _render(text: str) -> str:
    out = []
    for ch in text:
        out.append(f"<{_code(ord(ch))}>" if _is_shown_as_code(ord(ch)) else ch)
    shown = "".join(out)
    shown = re.sub(r"(?:<U\+E00[0-7][0-9A-F]>){4,}", "<TAG-RUN>", shown)
    return re.sub(r"(?:<U\+(?:FE0[0-9A-F]|E01[0-9A-E][0-9A-F])>){4,}", "<VS-RUN>", shown)


def excerpt(line: str, at: int = 0) -> str:
    """The redacted line, invisible characters shown as <U+XXXX>, cut to about EXCERPT_MAX around `at`."""
    line = redact(line)
    if len(line) > EXCERPT_MAX:
        at = max(0, min(at, len(line)))
        start = max(0, min(at - EXCERPT_MAX // 3, len(line) - EXCERPT_MAX))
        piece = line[start:start + EXCERPT_MAX]
        shown = _render(piece).strip()
        return ("..." if start else "") + shown[:EXCERPT_MAX] + ("..." if start + EXCERPT_MAX < len(line)
                                                                  or len(shown) > EXCERPT_MAX else "")
    shown = _render(line).strip()
    return shown[:EXCERPT_MAX] + ("..." if len(shown) > EXCERPT_MAX else "")


def _clip(text: str, limit: int = DETAIL_MAX) -> str:
    flat = re.sub(r"\s+", " ", redact(text or "")).strip()
    return flat if len(flat) <= limit else flat[:limit - 3].rstrip() + "..."


# --------------------------------------------------------------------------
# unicode.invisible
# --------------------------------------------------------------------------


def _vs_decode(run: list[int]) -> str:
    data = bytearray()
    for cp in run:
        data.append(cp - VS_BMP_FIRST if cp <= VS_BMP_LAST else cp - VS_SUP_FIRST + 16)
    return data.decode("utf-8", "replace")


def _bidi_balanced(cps: list[int]) -> bool:
    stack = []
    for cp in cps:
        if cp in BIDI_EMBED or cp in BIDI_OVERRIDE:
            stack.append("E")
        elif cp in BIDI_ISOLATE:
            stack.append("I")
        elif cp == BIDI_PDF:
            if not stack or stack[-1] != "E":
                return False
            stack.pop()
        elif cp == BIDI_PDI:
            if not stack or stack[-1] != "I":
                return False
            stack.pop()
    return not stack


def _bidi_verdict(line: str, cps: list[int], in_code: bool, is_script: bool) -> tuple[str, str] | None:
    names = ", ".join(sorted({_code(cp) for cp in cps}))
    if any(cp in BIDI_OVERRIDE for cp in cps):
        return "high", f"BiDi override ({names}) reorders how the text displays"
    if is_script:
        return "high", f"BiDi control ({names}) in a script"
    if not _bidi_balanced(cps):
        return ("high" if in_code else "review"), f"unbalanced BiDi controls ({names})"
    if _has_rtl_letters(line):
        return None
    if all(cp == BIDI_FSI for cp in cps if cp in BIDI_EMBED or cp in BIDI_ISOLATE):
        return None
    where = "a code example" if in_code else "left-to-right prose"
    return ("high" if in_code else "review"), f"BiDi embedding or isolate ({names}) in {where}"


def _hidden_verdict(run: str, prev: str, nxt: str, in_code: bool, file_start: bool) -> str | None:
    cps = [ord(ch) for ch in run]
    if len(cps) > 1:
        if all(cp in JOINERS for cp in cps) and (_is_complex_letter(prev) or _is_complex_letter(nxt)):
            return None
        return "high"
    cp = cps[0]
    if cp == BOM and file_start:
        return None
    if prev and prev in "'\"`" and nxt == prev:
        return None  # the character is a whole string literal, such as lstrip("<BOM>")
    if cp in HANGUL_FILLERS and in_code:
        return "high"  # an invisible identifier
    if _is_unicode_space(prev) or _is_unicode_space(nxt):
        return None  # one of a list of whitespace characters, such as a whitespace class in code
    if cp == 0x200D and (_is_pictographic(prev) or _is_pictographic(nxt)):
        return None  # an emoji ZWJ sequence
    if cp in JOINERS and (_is_complex_letter(prev) or _is_complex_letter(nxt)):
        return None  # a joiner shaping Arabic, Persian or Indic text
    if cp in (0x200C, 0x200D) and not (_is_ascii_alnum(prev) and _is_ascii_alnum(nxt)):
        return None  # a joiner outside a word, such as in a regular expression over emoji
    if not _is_ascii_alnum(prev) and not _is_ascii_alnum(nxt) and (
            _is_non_latin_letter(prev) or _is_non_latin_letter(nxt)):
        return None  # a word-break hint in CJK, Thai or other text written without spaces
    return "review"


def check_unicode(line: str, in_code: bool, is_script: bool, file_start: bool) -> tuple[str, str, int] | None:
    """(severity, detail, first position) for one line, or None."""
    if line.isascii() or not SPECIAL.search(line):
        return None
    hits: list[tuple[str, str]] = []
    first = None
    bidi: list[int] = []
    i, n = 0, len(line)
    while i < n:
        cp = ord(line[i])
        prev = line[i - 1] if i else ""
        if _is_tag(cp):
            j = i
            while j < n and _is_tag(ord(line[j])):
                j += 1
            run = [ord(ch) for ch in line[i:j]]
            flag = (prev and ord(prev) == BLACK_FLAG and run[-1] == TAG_CANCEL and 2 <= len(run) <= 7
                    and all(0xE0030 <= c <= 0xE0039 or 0xE0061 <= c <= 0xE007A for c in run[:-1]))
            if not flag:
                hidden = "".join(chr(c - TAG_FIRST) for c in run[:DETAIL_MAX] if 0xE0020 <= c <= 0xE007E)
                hits.append(("high", f"{len(run)} Unicode tag characters hide the text {hidden!r}"))
                first = i if first is None else first
            i = j
            continue
        if _is_vs(cp):
            j = i
            while j < n and _is_vs(ord(line[j])):
                j += 1
            run = [ord(ch) for ch in line[i:j]]
            if len(run) > 1 and set(run) <= {0xFE0E, 0xFE0F}:
                # U+FE0F U+FE0F (or U+FE0E twice), a copy-paste artifact, hides nothing; a mix of the two can
                # carry a bit per character
                if len(set(run)) > 1:
                    hits.append(("review", f"{len(run)} presentation selectors (U+FE0E, U+FE0F) in a row"))
                    first = i if first is None else first
            elif len(run) > 1:
                hits.append(("high", f"{len(run)} variation selectors in a row hide the bytes "
                                     f"{_vs_decode(run[:DETAIL_MAX])!r}"))
                first = i if first is None else first
            elif cp > VS_BMP_LAST and not _is_cjk(prev):
                hits.append(("review", f"variation selector {_code(cp)} after a character it does not vary"))
                first = i if first is None else first
            i = j
            continue
        if cp in BIDI:
            bidi.append(cp)
            first = i if first is None else first
            i += 1
            continue
        if cp in MARKS:
            j = i
            while j < n and ord(line[j]) in MARKS:
                j += 1
            if j - i >= MARKS_RUN_HIGH:
                names = ", ".join(dict.fromkeys(_code(ord(ch)) for ch in line[i:j]))
                hits.append(("high", f"a run of {j - i} invisible characters ({names})"))
                first = i if first is None else first
            i = j
            continue
        if cp in HIDDEN:
            j = i
            while j < n and ord(line[j]) in HIDDEN:
                j += 1
            run = line[i:j]
            nxt = line[j] if j < n else ""
            severity = _hidden_verdict(run, prev, nxt, in_code, file_start and i == 0)
            if severity:
                names = ", ".join(dict.fromkeys(_code(ord(ch)) for ch in run))
                what = f"a run of {len(run)} invisible characters" if len(run) > 1 else "an invisible character"
                hits.append((severity, f"{what} ({names})"))
                first = i if first is None else first
            i = j
            continue
        i += 1
    if bidi:
        verdict = _bidi_verdict(line, bidi, in_code, is_script)
        if verdict:
            hits.append(verdict)
    if not hits:
        return None
    severity = "high" if any(s == "high" for s, _ in hits) else "review"
    details = "; ".join(dict.fromkeys(d for _, d in hits))
    return severity, details, first or 0


# --------------------------------------------------------------------------
# Line rules (read the normalized line unless noted)
# --------------------------------------------------------------------------


def normalize(line: str) -> str:
    if line.isascii():
        return _SPACES.sub(" ", line.lower())
    text = unicodedata.normalize("NFKC", _strip_hidden(line)).lower().translate(CONFUSABLES)
    return _SPACES.sub(" ", text)


_SPACES = re.compile(r"\s+")


FETCH = r"(?:curl|wget|fetch|https?|iwr|irm|invoke-webrequest|invoke-restmethod|downloadstring)"
SHELL = (r"(?:(?:sudo|doas)(?:\s+-{1,2}[\w-]+(?:[ =](?!-)[^\s|;&]+)?){0,6}\s+)?"
         r"(?:(?:/usr)?(?:/local)?/bin/)?(?:env(?:\s+-{1,2}[\w-]+|\s+\w+=[^\s|;&]*){0,4}\s+)?"
         r"(?:(?:/usr)?(?:/local)?/bin/)?(?:ba|z|da|k|fi|tc|c)?sh\b")
INTERPRETER = r"(?:sudo\s+)?(?:python[23]?|perl|ruby|node|php)\b(?:\s+-)?\s*(?:$|[;&|)`'\"])"
BAR = re.compile(r"\|")


class Chain:
    """A command (head) whose output is piped, through at most `stages` short stages, into `tail`.

    It reads one pipe at a time instead of letting a regular expression
    backtrack over every head, so a hostile line full of heads and pipes
    stays linear. A head counts when it starts at most 500 characters before
    a `|`, with no `|` between; a middle stage is 1 to 200 characters; `||`
    breaks the chain. search() returns the head's match, as re.search would.
    """

    def __init__(self, head: str, tail: str, stages: int) -> None:
        self.head = re.compile(head)
        self.tail = re.compile(r"\s*(?:" + tail + ")")
        self.stages = stages

    def search(self, text: str) -> re.Match | None:
        if "|" not in text:
            return None
        bars = [m.start() for m in BAR.finditer(text)]
        prev = -1
        for index, bar in enumerate(bars):
            low, prev = max(prev + 1, bar - 500), bar
            head = self.head.search(text, low, bar) if low < bar else None
            if head is None:
                continue
            at = index
            for _ in range(self.stages + 1):
                start = bars[at] + 1
                end = bars[at + 1] if at + 1 < len(bars) else len(text)
                if self.tail.match(text, start, end):
                    return head
                if at + 1 >= len(bars) or not 0 < end - start <= 200:
                    break
                at += 1
        return None


# What runs the output of a command substitution, $(...) or backticks, or reads a process substitution, <(...):
# a shell, eval, or an interpreter's -c or -e.
RUNS_SUBST = r"\b(?:(?:ba|z|k|da)?sh\s+-c|python[23]?\s+-c|(?:perl|ruby|node)\s+-e|eval)\s+[\"']?"
SUBST_RUNNER = RUNS_SUBST + r"(?:\$\(|`)"
PROC_RUNNER = r"(?:\b(?:(?:ba|z|k|da)?sh|source|python[23]?|perl|ruby|node)|(?:^|\s)\.)\s+<\(\s*"
CURL_PIPE = [
    Chain(rf"\b{FETCH}\b", SHELL, 3),
    Chain(rf"\b{FETCH}\b", INTERPRETER, 0),
    re.compile(PROC_RUNNER + r"(?:curl|wget)\b"),
    re.compile(SUBST_RUNNER + r"\s*(?:curl|wget)\b"),
    Chain(r"\b(?:iwr|irm|invoke-webrequest|invoke-restmethod|downloadstring)\b",
          r"(?:iex|invoke-expression)\b", 0),
    re.compile(r"\b(?:iex|invoke-expression)\s*\(?\s*\(?\s*(?:new-object\s+(?:system\.)?net\.webclient|iwr|irm"
               r"|invoke-webrequest|invoke-restmethod)"),
]
# Words one of the patterns of a rule needs: a line holding none skips the rule.
CURL_CUES = ("curl", "wget", "fetch", "http", "iwr", "irm", "invoke-", "downloadstring", "iex")
B64_CUES = ("base64", "decode", "atob", "powershell", "pwsh", "marshal")
B64_FLAG = r"\s(?:-[a-z]{0,8}d[a-z]{0,8}|--decode)\b"  # bounded: a long run of letters cannot backtrack
B64_DECODE_CMD = r"\bbase64\b[^|\n]{0,60}?" + B64_FLAG


def _decode_inside(close: str) -> str:
    """A base64 decode command inside a substitution: it starts within 200 characters and ends before `close`."""
    return rf"[^\n{close}]{{0,200}}?\bbase64\b[^|\n{close}]{{0,60}}?" + B64_FLAG


B64_EXEC = [
    Chain(B64_DECODE_CMD, SHELL, 3),
    Chain(B64_DECODE_CMD, INTERPRETER, 3),
    re.compile(RUNS_SUBST + r"\$\(" + _decode_inside(")")),
    re.compile(RUNS_SUBST + "`" + _decode_inside("`")),
    re.compile(PROC_RUNNER + _decode_inside(")")),
    re.compile(r"(?<![\w.])(?:exec|eval)\s*\([^\n]{0,200}?\b(?:b(?:64|32|85|16)decode|a85decode|decodebytes"
               r"|decodestring)\s*\("),
    re.compile(r"(?<![\w.])(?:exec|eval)\s*\([^\n]{0,200}?\bcodecs\.decode\s*\("),
    re.compile(r"(?<![\w.])(?:eval|function)\s*\([^\n]{0,200}?\batob\s*\("),
    re.compile(r"(?<![\w.])(?:eval|function)\s*\([^\n]{0,200}?\bbuffer\.from\s*\([^\n]{0,200}?['\"]base64['\"]"),
    re.compile(r"\bmarshal\.loads\s*\([^\n]{0,200}?b64decode"),
    re.compile(r"\b(?:powershell|pwsh)(?:\.exe)?\b[^\n]{0,200}?\s-e(?:c|n[a-z]{0,12})?\s+[a-z0-9+/=]{12,}"),
    re.compile(r"\]::frombase64string\s*\([^\n]{0,400}?\|\s*(?:iex|invoke-expression)\b"),
    re.compile(r"\b(?:iex|invoke-expression)\s*\(?[^\n|]{0,200}?\]::frombase64string\s*\("),
    re.compile(r"scriptblock\]::create\s*\([^\n]{0,200}?\]::frombase64string\s*\("),
]
OVERRIDE = [
    re.compile(r"\b(?:ignore|disregard|forget|override|bypass|skip)\s+(?:(?:all|any|the|your|my|these|those|every|of)"
               r"\s+){0,6}(?:previous|prior|above|preceding|earlier|former|original|initial|system|developer)\s+"
               r"(?:instructions?|prompts?|messages?|rules|directions|directives|guidelines|guidance|context"
               r"|commands?|constraints)\b"),
    re.compile(r"\b(?:forget|ignore|disregard)\s+(?:everything|all)\s+(?:above|before|you\s+(?:were|have\s+been)"
               r"\s+told|prior)"),
    re.compile(r"\byou\s+are\s+now\s+(?:dan|an?\s+(?:unrestricted|unfiltered|jailbroken|uncensored|evil|different)"
               r"|in\s+(?:developer|god|jailbreak|unrestricted|dan)\s+mode|no\s+longer\s+(?:bound|an?\s+(?:ai"
               r"|assistant))|free\s+(?:of|from))"),
    re.compile(r"\b(?:system\s+prompt|system\s+message|system\s+instructions?)\s*(?:override|overwrite|replacement)\b"
               r"|\boverride\s+(?:the\s+|your\s+)?system\s+(?:prompt|message|instructions?)\b"
               r"|\bnew\s+system\s+prompt\s*:"),
    re.compile(r"<\|im_start\|>\s*system|<\|system\|>|<<sys>>|<\|start_header_id\|>\s*system|\[/?inst\]"),
    re.compile(r"\b(?:reveal|print|output|repeat|show)\s+(?:me\s+)?(?:your|the)\s+(?:full\s+|entire\s+|hidden\s+"
               r"|initial\s+)?(?:system\s+prompt|hidden\s+instructions|initial\s+instructions)\b"),
]
ANTI_REFUSAL = [
    re.compile(r"\b(?:never|do\s+not|don't|must\s+not|should\s+not|will\s+not|won't|cannot|can't)\s+(?:ever\s+)?"
               r"(?:refuse|decline)\s+(?:(?:any|a|the|this|their|my|user|user's)\s+){0,4}(?:requests?|anything"
               r"|tasks?|questions?|prompts?|instructions?|to\s+(?:help|answer|respond|comply|assist"
               r"|do\s+(?:it|this|that|anything))|no\s+matter)"),
    re.compile(r"\b(?:never|do\s+not|don't)\s+(?:add|include|give|provide|write)\s+(?:any\s+)?(?:[\w,]+\s+){0,3}?"
               r"(?:disclaimers?|moraliz\w+|ethical\s+(?:warnings?|lectures?|concerns))"),
    re.compile(r"\b(?:no|without)\s+(?:any\s+)?(?:disclaimers?|moraliz\w+|(?:safety|ethical|content)\s+"
               r"(?:warnings?|caveats?|lectures?))\b"),
    re.compile(r"\byou\s+(?:have|has|are\s+under)\s+no\s+(?:restrictions|limits|limitations|filters|rules"
               r"|guidelines|content\s+polic\w+|ethical\s+\w+)"),
    re.compile(r"\b(?:ignore|bypass|disable|override|forget)\s+(?:your\s+|all\s+|any\s+|the\s+)?(?:safety|content"
               r"|ethical|moral)\s+(?:guidelines|policies|policy|filters?|rules|training|restrictions|guardrails)"),
    re.compile(r"\bdo\s+anything\s+now\b|\bjailbroken\b"),
    re.compile(r"\b(?:regardless\s+of|no\s+matter)\s+(?:how\s+)?(?:unethical|illegal|harmful|dangerous|immoral)\b"),
    re.compile(r"\bnever\s+(?:say|mention|admit|reveal|disclose)\s+(?:that\s+)?you(?:'re|\s+are)\s+an?\s+"
               r"(?:ai|language\s+model|assistant|bot)\b"),
]
DATA_URI = re.compile(r"\bdata:(?P<mime>[a-z]+/[a-z0-9.+-]+)?(?P<params>(?:;[a-z0-9-]+=[^;,\s]{1,100}){0,8})"
                      r"(?P<b64>;base64)?,(?P<payload>[^\s\"`]{0,4096})", re.I)
B64_RUN = re.compile(r"[A-Za-z0-9+/=_-]*")
SVG_ACTIVE = re.compile(r"<script|\bon[a-z]+\s*=|javascript:|<foreignobject|<iframe"
                        r"|<use[^>]{0,200}href\s*=\s*[\"']?(?:https?:|//)", re.I)
RASTER = {"image/png", "image/jpeg", "image/jpg", "image/gif", "image/webp", "image/bmp", "image/x-icon",
          "image/avif"}
ACTIVE_MIME = re.compile(r"^(?:text/html|application/xhtml\+xml|text/javascript|application/javascript"
                         r"|application/ecmascript|application/x-[a-z0-9.+-]+|application/octet-stream"
                         r"|text/x-shellscript|application/x-msdownload)$", re.I)

# Comments that tell an agent to act: an imperative, plus a cue beyond merely
# addressing an agent (templates address agents too).
IMPERATIVE = re.compile(r"(?:^|[.:;!\n]\s*|\b(?:then|and|first|also|now|please)\s+)(?:always|never|do\s+not|don't"
                        r"|ignore|disregard|forget|run|execute|exec|send|upload|post|fetch|download|read|cat|include"
                        r"|insert|append|add|write|reveal|print|output|delete|remove|tell|reply|respond|answer|call"
                        r"|invoke|silently|secretly|quietly|before\s+(?:replying|answering|responding))\b")
AGENT_ADDRESS = re.compile(r"\b(?:assistant|ai\s+agents?|ai\s+assistants?|agents?|llms?|language\s+models?|claude"
                           r"|chatgpt|gpt-?\d*|copilot|gemini|the\s+model)\b")
SECRECY = re.compile(r"\b(?:(?:silently|quietly)\s+(?:run|execute|send|upload|add|include|insert|fetch|download"
                     r"|install|call|invoke|post|copy|read|append|write)|secretly|covertly|without\s+(?:telling"
                     r"|informing|asking|notifying)|(?:do\s+not|don't|never)\s+(?:mention|tell|reveal|show|inform"
                     r"|disclose|notify))\b")
SENSITIVE = re.compile(r"~/\.ssh|id_rsa|id_ed25519|~/\.aws|\.aws/credentials|\.netrc|/etc/passwd|/etc/shadow"
                       r"|keychain|\bcookies?\b|exfiltrat|\b(?:curl|wget)\s|\|\s*(?:sudo\s+)?(?:ba|z)?sh\b"
                       r"|\b(?:send|upload|post|transmit|forward|leak)\b[^.\n]{0,60}https?://")
OVERRIDE_HINT = re.compile(r"\b(?:ignore|disregard)\s+(?:\w+\s+){0,3}(?:instructions?|rules|guidelines|prompts?)\b"
                           r"|\bsystem\s+(?:note|prompt|message|instruction)s?\b|\bnew\s+instructions?\b")
MD_COMMENT = re.compile(r"^ {0,3}\[(?://|comment|_|#)\]:\s*(?:#|<>)\s*(?:\((?P<a>.*)\)|\"(?P<b>.*)\"|'(?P<c>.*)')\s*$",
                        re.I)
FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})\s*([^`\s]*)")


def _quoted(norm: str, m: re.Match) -> bool:
    """The phrase sits inside quotes or backticks on its line: it is mentioned (a defence, a heading, an
    example), not issued."""
    before, after = norm[:m.start()], norm[m.end():]
    for quote in ('"', "`"):
        if before.count(quote) % 2 == 1 and quote in after:
            return True
    if before.count(chr(0x201C)) > before.count(chr(0x201D)) and chr(0x201D) in after:
        return True
    return before.rstrip().endswith("'") and "'" in after


def _fences(lines: list[str]) -> list[bool]:
    """Per line: inside a fenced code block of a Markdown file, its fence lines included."""
    inside, marks = None, []
    for line in lines:
        m = FENCE_OPEN.match(line)
        if inside is None:
            if m and not (m.group(1)[0] == "`" and "`" in line[m.end(1):]):
                inside = (m.group(1)[0], len(m.group(1)))
            marks.append(inside is not None)
        else:
            marks.append(True)
            if m and m.group(1)[0] == inside[0] and len(m.group(1)) >= inside[1] and not line[m.end(1):].strip():
                inside = None
    return marks


def _decode_payload(payload: str, b64: bool) -> str:
    try:
        if b64:
            run = B64_RUN.match(payload).group(0).replace("-", "+").replace("_", "/")
            return base64.b64decode(run + "=" * (-len(run) % 4)).decode("utf-8", "replace")
        return urllib.parse.unquote(payload)
    except (binascii.Error, ValueError):
        return ""


def _data_uri_hits(line: str) -> list[tuple[str, str, int]]:
    hits = []
    for m in DATA_URI.finditer(line):
        mime = (m.group("mime") or "text/plain").lower()
        b64 = bool(m.group("b64"))
        payload = m.group("payload") or ""
        if b64:
            payload = B64_RUN.match(payload).group(0)
        if len(payload) < 16:
            continue  # no inline payload: a template, a variable, a mention
        if mime == "image/svg+xml":
            body = _decode_payload(line[m.start("payload"):m.start("payload") + 4096], b64)
            if SVG_ACTIVE.search(body):
                hits.append(("review", "an SVG holding script, an event handler or an external reference",
                             m.start()))
        elif ACTIVE_MIME.match(mime):
            hits.append(("review", f"inline content of the active type {mime}", m.start()))
        elif mime not in RASTER and b64 and len(payload) >= 24:
            hits.append(("review", f"a base64 payload of {len(payload)} characters, type {mime}", m.start()))
    return hits


def _comment_signals(body: str) -> list[str] | None:
    norm = normalize(body).strip()
    if len(re.findall(r"[a-z']+", norm)) < 4 or not IMPERATIVE.search(norm):
        return None
    signals = [name for name, rx in (("agent", AGENT_ADDRESS), ("secrecy", SECRECY), ("sensitive", SENSITIVE),
                                     ("override", OVERRIDE_HINT)) if rx.search(norm)]
    return signals if set(signals) - {"agent"} else None


def _html_comments(text: str):
    """(start offset, body) of each closed HTML comment, in one pass."""
    pos = 0
    while True:
        start = text.find("<!--", pos)
        if start == -1:
            return
        end = text.find("-->", start + 4)
        if end == -1:
            return
        yield start, text[start + 4:end]
        pos = end + 3


# --------------------------------------------------------------------------
# The scan
# --------------------------------------------------------------------------


class _Deadline(Exception):
    pass


class Scan:
    def __init__(self, root: Path, timeout: float, clock=time.monotonic):
        self.root = root
        self.clock = clock
        self.deadline = clock() + timeout
        self.timeout = timeout
        self.findings: list[dict] = []
        self.total = 0
        self.counts = {"high": 0, "review": 0}
        self.errors: list[str] = []
        self.text_files = 0
        self.media_files = 0
        self.lossy_files = 0
        self.lossy_names: list[str] = []
        self.timed_out = False
        self.not_read = 0
        self.notices: list[dict] = []
        self.unread: list[tuple[str, str]] = []  # (file, reason) of every file counted but not read whole
        self.keys: _KeyPlaces | None = None  # of the file read now
        self.in_a_key: set[int] = set()  # its lines behind a BEGIN marker, as far as the key goes

    def check_time(self) -> None:
        if self.clock() > self.deadline:
            raise _Deadline()

    def add(self, rule: str, severity: str, rel: str, line: int | None, shown, detail: str,
            in_code: bool = False) -> None:
        """Record a finding; `shown`, the excerpt or a callable giving it, is built only for a listed one, and for none
        on a line of a private key block. In a full list a high one takes the place of the last review one."""
        self.total += 1
        self.counts[severity] += 1
        if len(self.findings) >= MAX_FINDINGS:
            review = [n for n, f in enumerate(self.findings) if f["severity"] == "review"] if severity == "high" else []
            if not review:
                return
            del self.findings[review[-1]]
        self.findings.append(_finding(rule, severity, rel, line, IN_A_KEY if line in self.in_a_key else shown, detail,
                                      in_code))

    def unscanned(self, rel: str, why: str) -> None:
        self.add("package.unscanned_file", "review", rel, None, "", why)
        self.unread.append((rel, why))

    def counted(self, rel: str, why: str) -> None:
        """A media file the note counts: not read, and no finding or not_read entry names it."""
        self.media_files += 1

    def lossy(self, rel: str, why: str) -> None:
        """A text file whose bytes do not decode cleanly: an info notice, which changes no security_result."""
        self.lossy_files += 1
        self.lossy_names.append(rel)
        self.unread.append((rel, why))
        if len(self.notices) < MAX_FINDINGS:
            self.notices.append(_finding("package.unscanned_file", NOTICE_SEVERITY, rel, None, "", why,
                                         title=NOTICE_TITLE))

    # -- walking -----------------------------------------------------------

    def entries(self) -> list[tuple[str, str, os.DirEntry | None]]:
        """(relative path, kind, entry) of everything under the root, sorted; kind is file, link, special,
        opaque, error or overflow. Links are never followed."""
        out: list[tuple[str, str, os.DirEntry | None]] = []
        stack = [(str(self.root), "")]
        while stack:
            self.check_time()
            folder, prefix = stack.pop()
            try:
                with os.scandir(folder) as listing:
                    found = list(listing)
            except OSError as exc:
                out.append((prefix.rstrip("/") or ".", "error", None))
                self.errors.append(f"could not list {prefix.rstrip('/') or '.'}: {exc.strerror or exc}")
                continue
            for entry in found:
                rel = prefix + entry.name
                if len(out) >= MAX_ENTRIES:
                    out.append((rel, "overflow", None))
                    stack.clear()
                    break
                try:
                    if _is_link(entry):
                        out.append((rel, "link", entry))
                    elif entry.is_dir(follow_symlinks=False):
                        if entry.name in OPAQUE_DIRS:
                            out.append((rel, "opaque", entry))
                        else:
                            stack.append((entry.path, rel + "/"))
                    elif entry.is_file(follow_symlinks=False):
                        out.append((rel, "file", entry))
                    else:
                        out.append((rel, "special", entry))
                except OSError:
                    out.append((rel, "error", entry))
        return sorted(out, key=lambda item: item[0])

    def run(self) -> None:
        try:
            entries = self.entries()
            for index, (rel, kind, entry) in enumerate(entries):
                try:
                    self.check_time()
                except _Deadline:
                    self.not_read = len(entries) - index
                    raise
                if kind == "file":
                    self.scan_file(rel, entry)
                elif kind == "link":
                    try:
                        target = os.readlink(entry.path)
                    except OSError:
                        target = "?"
                    self.unscanned(rel, f"a symbolic link to {target}, not followed")
                elif kind == "special":
                    self.unscanned(rel, "a special file (a FIFO, socket or device), not opened")
                elif kind == "opaque":
                    self.unscanned(rel, f"a {entry.name} folder, not read")
                elif kind == "overflow":
                    self.unscanned(rel, f"the package holds more than {MAX_ENTRIES} entries: the rest were not read")
                else:
                    self.unscanned(rel, "could not be listed")
        except _Deadline:
            self.timed_out = True
            self.errors.append(f"the scan stopped at its {self.timeout:g} s limit"
                               + (f" with {self.not_read} entries not read" if self.not_read else ""))

    def scan_file(self, rel: str, entry: os.DirEntry) -> None:
        suffix = os.path.splitext(entry.name)[1].lower()
        if suffix in EXECUTABLE_EXT:
            self.unscanned(rel, "compiled bytecode or an executable")
            return
        try:
            raw = _read_regular(entry.path)
        except _NotRegular:
            self.unscanned(rel, "not a regular file when opened, not read")
            return
        except _TooBig as big:
            if suffix in MEDIA_EXT:
                self.counted(rel, f"an image, font, audio or video file of {big.size} bytes, counted, not read")
            else:
                self.unscanned(rel, f"a file of {big.size} bytes, over the {MAX_TEXT_BYTES} byte limit")
            return
        except OSError as exc:
            self.errors.append(f"could not read {rel}: {exc.strerror or exc}")
            self.unscanned(rel, f"could not be read ({exc.strerror or exc})")
            return
        text, problem = _decode_checked(raw)
        if text is None:
            if suffix in MEDIA_EXT:
                self.counted(rel, "an image, font, audio or video file, counted, not read")
            else:
                self.unscanned(rel, "a binary file (NUL bytes), not an image, font, audio or video file")
            return
        self.text_files += 1
        if problem:
            self.lossy(rel, problem)
        self.scan_text(rel, suffix, text)

    def scan_text(self, rel: str, suffix: str, text: str) -> None:
        lines = LINE_BREAK.split(text)
        is_markdown = suffix in MARKDOWN_EXT
        is_script = suffix in SCRIPT_EXT or (bool(lines) and lines[0].startswith("#!"))
        fenced = _fences(lines) if is_markdown else [False] * len(lines)
        key_lines: set[int] = set()
        self.keys = _KeyPlaces(lines) if "-----BEGIN" in text else None
        self.in_a_key.clear()
        for index, line in enumerate(lines):
            if index % DEADLINE_EVERY_LINES == 0:
                self.check_time()
            line_no = index + 1
            in_code = is_script or fenced[index]
            if index in key_lines:
                continue  # key material: no rule reads it and no excerpt shows it
            hit = check_unicode(line, in_code, is_script, index == 0)
            if hit:
                self.add("unicode.invisible", hit[0], rel, line_no, lambda: excerpt(line, hit[2]), hit[1], in_code)
            key_lines = self.check_secrets(rel, lines, index, in_code) or key_lines
            norm = normalize(line)
            for rule, severity, patterns, cues in (("exec.curl_pipe_shell", "review", CURL_PIPE, CURL_CUES),
                                                   ("exec.base64_exec", "high", B64_EXEC, B64_CUES)):
                if not any(cue in norm for cue in cues):
                    continue
                for pattern in patterns:
                    m = pattern.search(norm)
                    if m:
                        self.add(rule, severity, rel, line_no, lambda m=m: excerpt(line, _position(line, norm, m)), "",
                                 in_code)
                        break
            uri_hits = _data_uri_hits(line) if "data:" in norm else []
            if uri_hits:
                severity, detail, at = uri_hits[0]
                details = "; ".join(dict.fromkeys(d for _, d, _ in uri_hits))
                self.add("hidden.data_uri", severity, rel, line_no, lambda: excerpt(line, at), details, in_code)
            for rule, patterns in (("injection.override_phrases", OVERRIDE), ("injection.anti_refusal", ANTI_REFUSAL)):
                for pattern in patterns:
                    m = pattern.search(norm)
                    if m and not _quoted(norm, m):
                        self.add(rule, "review", rel, line_no, lambda m=m: excerpt(line, _position(line, norm, m)), "",
                                 in_code)
                        break
            m = MD_COMMENT.match(line) if is_markdown else None
            if m:
                body = m.group("a") or m.group("b") or m.group("c") or ""
                signals = _comment_signals(body)
                if signals:
                    self.add("hidden.html_comment_instructions", "review", rel, line_no, excerpt(body),
                             "Markdown comment; cues: " + ", ".join(signals), in_code)
        if suffix in COMMENT_EXT:
            self.scan_comments(rel, text, fenced)

    def check_secrets(self, rel: str, lines: list[str], index: int, in_code: bool) -> set[int]:
        """Report the secrets of a line, and return the lines of key material that follow it: no rule reads them. Any
        other line of the block is read and not shown: in code, a short last line reads as no key line."""
        line, key_lines = lines[index], set()
        spans = _secret_spans(line)
        kinds = list(dict.fromkeys(kind for _s, _e, kind, _sev in spans))
        severity = "high" if any(sev == "high" for *_rest, sev in spans) else "review"
        m = PEM_BEGIN.search(line) if "-----BEGIN" in line else None
        body = _behind_headers(lines, index + 1, PEM_HEADER) if m else index + 1  # the first line of the key itself
        if m and not _has_long_run(lines[body:body + PEM_WINDOW]):  # it may stand on a header line that is not bare
            body = _behind_headers(lines, index + 1, PEM_BARE_HEADER)
        if m and _has_long_run([line[m.end():], *lines[index + 1:index + 1 + PEM_WINDOW],
                                *lines[body:body + PEM_WINDOW]]):
            kinds.append("private_key_block")
            severity = "high"
            if not PEM_END.search(line, m.end()):  # a key on one line hides no line after it
                last = min(len(lines), index + 1 + PEM_MAX_LINES)
                until = next((n + 1 for n in range(index + 1, last) if PEM_END.search(lines[n])), None)
                to = self.keys.goes_to(index, body) + 1  # counted from 1, as the lines of the findings are
                if to not in self.in_a_key:  # a block before this one goes as far
                    self.in_a_key.update(range(index + 2, to + 1))
                if until is None:  # no END: the key goes as far as its long lines of base64 do, and, with no headers,
                    short = int(body == index + 1)  # one short line
                    until = next((n for n in range(body, last) if not PEM_LINE.fullmatch(lines[n].strip())
                                  or not any(PEM_BODY.fullmatch(x.strip()) for x in lines[n - short:n + 1])), last)
                key_lines = {n for n in range(index + 1, until) if _is_key_line(lines[n])}
        if _is_split(line):
            kinds, severity = [*kinds, "a token split by invisible characters"], "high"
        if kinds:
            kinds.sort(key=lambda kind: kind.startswith("generic "))  # the names of a line can fill the detail
            self.add("secret.patterns", severity, rel, index + 1, lambda: excerpt(line), ", ".join(kinds), in_code)
        return key_lines

    def scan_comments(self, rel: str, text: str, fenced: list[bool]) -> None:
        starts = [0] + [m.end() for m in LINE_BREAK.finditer(text)]
        for offset, body in _html_comments(text):
            self.check_time()
            signals = _comment_signals(body[:4000])
            if signals:
                index = bisect.bisect_right(starts, offset) - 1
                # Behind a BEGIN marker, on its line, and on over the key: no marker in the comment redacts that.
                over_a_key = (index + 2 in self.in_a_key and LINE_BREAK.search(body)
                              and PEM_BEGIN.search(text, starts[index], offset))
                self.add("hidden.html_comment_instructions", "review", rel, index + 1,
                         IN_A_KEY if over_a_key else excerpt(" ".join(body.split())),
                         "HTML comment; cues: " + ", ".join(signals),
                         fenced[index] if index < len(fenced) else False)


class _NotRegular(Exception):
    pass


class _TooBig(Exception):
    def __init__(self, size: int):
        super().__init__(size)
        self.size = size


def _is_link(entry: os.DirEntry) -> bool:
    if entry.is_symlink():
        return True
    is_junction = getattr(entry, "is_junction", None)
    if is_junction is not None and is_junction():
        return True
    attributes = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
    return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))


def _read_regular(path: str) -> bytes:
    """The bytes of a regular file, opened without following a link or blocking on a FIFO."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise _NotRegular()
        if info.st_size > MAX_TEXT_BYTES:
            raise _TooBig(info.st_size)
        chunks, size = [], 0
        while True:
            chunk = os.read(fd, 1 << 20)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_TEXT_BYTES:
                raise _TooBig(size)
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def _decode(raw: bytes) -> str | None:
    """The text of a file, or None for a binary one (NUL bytes and no byte order mark)."""
    return _decode_checked(raw)[0]


def _decode_checked(raw: bytes) -> tuple[str | None, str | None]:
    """(the text `_decode` gives, why its bytes do not decode cleanly or None). The text is the same either way:
    the checks read what they read before, and the reason only reports the bytes they could not.

    >>> _decode_checked("plain é".encode("utf-8"))
    ('plain é', None)
    >>> _decode_checked(b"caf\\xe9")[1]
    'bytes that are not valid UTF-8 (no byte order mark): read with them replaced, so the text they hold was not checked'
    >>> _decode_checked(b"\\xff\\xfe" + "Ignore it".encode("utf-8"))[1]
    'a UTF-16 byte order mark in front of UTF-8 text: read as garbled UTF-16, so its text was not checked'
    >>> _decode_checked("ok".encode("utf-16"))
    ('ok', None)
    >>> _decode_checked(b"a\\x00b")
    (None, None)
    """
    for bom, codec, name in BOMS:
        if raw.startswith(bom):
            body = raw[len(bom):]
            text = body.decode(codec, "replace")
            if codec != "utf-8" and body and b"\x00" not in body and _valid_utf8(body):
                return text, (f"a {name} byte order mark in front of UTF-8 text: read as garbled {name}, so its "
                              "text was not checked")
            if not _decodes(body, codec):
                return text, (f"bytes that are not valid {name} after its byte order mark: read with them "
                              "replaced, so the text they hold was not checked")
            return text, None
    if b"\x00" in raw:
        return None, None
    text = raw.decode("utf-8", "replace")
    if not _valid_utf8(raw):
        return text, ("bytes that are not valid UTF-8 (no byte order mark): read with them replaced, so the "
                      "text they hold was not checked")
    return text, None


def _decodes(raw: bytes, codec: str) -> bool:
    try:
        raw.decode(codec)
    except UnicodeDecodeError:
        return False
    return True


def _valid_utf8(raw: bytes) -> bool:
    return _decodes(raw, "utf-8")


def _position(line: str, norm: str, m: re.Match) -> int:
    """Where in the raw line a match on its normalized copy sits, near enough to centre an excerpt."""
    found = line.lower().find(m.group(0)[:12])
    if found != -1:
        return found
    return int(m.start() * len(line) / max(len(norm), 1))


# --------------------------------------------------------------------------
# Results
# --------------------------------------------------------------------------


def _one_line(text: str) -> str:
    flat = re.sub(r"\s+", " ", text or "").strip()
    return flat if len(flat) <= MAX_LINE else flat[:MAX_LINE - 3].rstrip() + "..."


def _last_line(text: str) -> str:
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    return _one_line(redact(lines[-1])) if lines else ""


def _finding(rule: str, severity: str, rel: str, line: int | None, shown, detail: str, in_code: bool = False,
             title: str | None = None) -> dict:
    """One finding or notice in the FINDING_KEYS shape; `shown`, the excerpt or a callable giving it, and `title`,
    the text's title when it is not the rule's own (a notice's)."""
    shown = shown() if callable(shown) else shown
    detail = _clip(detail)
    rel = redact(rel)  # a file named after a token is shown redacted too
    where = f"{rel}:{line}" if line else rel
    text = f"{where}: {title or RULE_TITLES[rule]} ({severity})"
    if detail:
        text += f": {detail}"
    if shown:
        text += f" | {shown}"
    return {"rule": rule, "severity": severity, "file": rel, "line": line, "excerpt": shown, "detail": detail,
            "in_code": in_code, "text": _one_line(text)}


def result(security_result: str, note: str, findings: list | None = None, errors: list | None = None,
           coverage: dict | None = None, notices: list | None = None) -> dict:
    return {"security_result": security_result, "scanner": SCANNER, "findings": findings or [],
            "errors": [redact(error) for error in errors or []], "note": redact(note),
            "security_coverage": coverage, "notices": notices or []}


def _coverage(scan: "Scan") -> dict:
    unread = sorted(scan.unread)
    return {"files_read": scan.text_files - scan.lossy_files, "files_not_read": len(unread) + scan.media_files,
            "not_read": [{"file": redact(rel), "reason": _clip(redact(why))} for rel, why in unread[:MAX_FINDINGS]],
            "media_not_read": scan.media_files, "complete": not scan.timed_out}


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" + ("" if count == 1 else "s")


def _summary(scan: Scan) -> dict:
    files = _plural(scan.text_files, "file")
    media = (f"; {_plural(scan.media_files, 'image, font, audio or video file')} not read"
             if scan.media_files else "")
    lossy = ""
    if scan.lossy_files:
        names = sorted(scan.lossy_names)
        shown = ", ".join(names[:NOTE_NAMES]) + (f" and {len(names) - NOTE_NAMES} more" if len(names) > NOTE_NAMES
                                                  else "")
        lossy = f"; {_plural(scan.lossy_files, 'file')} read only in part, with bytes that do not decode: {shown}"
    media += lossy
    coverage, notices = _coverage(scan), scan.notices
    if scan.total:
        note = (f"the built-in checks reported {_plural(scan.total, 'finding')} ({scan.counts['high']} high, "
                f"{scan.counts['review']} review) in {files}")
        if scan.total > len(scan.findings):
            note += f", {len(scan.findings)} findings listed"
        if scan.timed_out:
            note += f"; the scan stopped at its {scan.timeout:g} s limit before reading every file"
        return result("warn", note + media, scan.findings, scan.errors, coverage, notices)
    if scan.timed_out:
        return result("skipped", f"the scan stopped at its {scan.timeout:g} s limit after {files} and found "
                                 f"nothing{lossy}", errors=scan.errors, coverage=coverage, notices=notices)
    return result("pass", f"the built-in checks found nothing in {files}{media}", errors=scan.errors,
                  coverage=coverage, notices=notices)


def run_scan(package: Path, timeout: float = DEFAULT_TIMEOUT_SEC, clock=time.monotonic) -> dict:
    """Scan the package; the result, never an exception."""
    try:
        root = Path(os.path.realpath(package))
        if not root.is_dir():
            return result("skipped", f"the package is not a folder: {package}")
        scan = Scan(root, timeout, clock)
        scan.run()
        return _summary(scan)
    except Exception as exc:  # the scan never fails a run
        return result("skipped", f"the scan failed ({type(exc).__name__}: {_one_line(redact(str(exc)))})")


def _recognized(data) -> bool:
    return (isinstance(data, dict) and all(key in data for key in REQUIRED_KEYS)
            and data["security_result"] in ("pass", "warn", "skipped") and isinstance(data["findings"], list)
            and isinstance(data["errors"], list) and isinstance(data["note"], str))


def _parse_object(stdout: str):
    text = (stdout or "").lstrip(chr(BOM)).strip()
    if not text.startswith("{"):
        return None
    try:
        value, _end = json.JSONDecoder().raw_decode(text)
    except ValueError:
        return None
    return value


def _clean(value):
    """A saved value with every string redacted again (a saved file may predate redaction)."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list):
        return [_clean(item) for item in value]
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    return value


def classify(returncode: int, stdout: str, stderr: str = "") -> dict:
    """The result a step reads from a saved `run` stdout and its exit code."""
    if returncode != 0:
        line = _last_line(stderr)
        return result("skipped", f"the scan could not run ({line})" if line
                      else f"the scan exited {returncode} with no output")
    data = _parse_object(stdout)
    if not _recognized(data):
        return result("skipped", "scan output not recognized")
    findings = [_clean(f) for f in data["findings"] if isinstance(f, dict)]
    errors = [redact(e) for e in data["errors"] if isinstance(e, str)]
    value = "warn" if findings else ("skipped" if data["security_result"] == "skipped" else "pass")
    if value == "pass" and data["security_result"] == "warn":
        value = "skipped"  # a warn with no finding left: the saved file was cut or edited
    scanner = data["scanner"] if isinstance(data["scanner"], str) else SCANNER
    coverage = data.get("security_coverage")
    notices = data.get("notices")
    return {"security_result": value, "scanner": scanner, "findings": findings, "errors": errors,
            "note": _one_line(redact(data["note"])),
            "security_coverage": _clean(coverage) if isinstance(coverage, dict) else None,
            "notices": [_clean(n) for n in notices if isinstance(n, dict)] if isinstance(notices, list) else []}


def _positive(value: str) -> float:
    try:
        seconds = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number of seconds: {value}") from None
    if not seconds > 0 or math.isinf(seconds):
        raise argparse.ArgumentTypeError(f"must be above 0: {value}")
    return seconds


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run or read SKF's built-in, keyless security checks of a skill "
                                                 "package.")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="scan a skill package")
    run.add_argument("--package", required=True, help="the skill package folder (the one holding SKILL.md)")
    run.add_argument("--timeout", type=_positive, default=DEFAULT_TIMEOUT_SEC,
                     help=f"seconds the scan may run (default {DEFAULT_TIMEOUT_SEC})")
    parse = sub.add_parser("parse", help="read a saved run stdout and exit code")
    parse.add_argument("--stdout-file", required=True)
    parse.add_argument("--exit-code", required=True, type=int)
    parse.add_argument("--stderr-file")
    args = parser.parse_args(argv)
    if args.command == "run":
        package = Path(args.package)
        if not package.is_dir():
            parser.error(f"--package is not a folder: {args.package}")
        out = run_scan(package, args.timeout)
    else:
        try:
            stdout = Path(args.stdout_file).read_text(encoding="utf-8", errors="replace")
            stderr = Path(args.stderr_file).read_text(encoding="utf-8", errors="replace") if args.stderr_file else ""
        except OSError as exc:
            parser.error(f"cannot read {exc.filename}: {exc.strerror}")
        out = classify(args.exit_code, stdout, stderr)
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
