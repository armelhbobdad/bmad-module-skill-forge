#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Signature Accuracy and Type Coverage for SKF test-skill, from checked per-file results.

coverage-check.md section 2 compares each documented signature with the
source and section 2b scores two categories from the comparison: Signature
Accuracy and Type Coverage, 22% and 14% of a contextual score. Which
signature differs is a judgment, made by a subagent that reads the source;
everything after it has one answer per input and runs here: the list of
signatures to compare, the schema check of each subagent result, the two
ratios and the gap records of the wrong signatures and of the
documentation errors a Deep-tier judge returns.

  plan   the comparisons to make. For each documented export with a
         signature (an inventory entry that carries `params`, `return_type`
         or `usage_signature`, a `method` only with an `owner`, below; a
         function's or a method's `params` counts when empty, its form for
         one that takes none; a `constant` holding a component carries the
         form the skill writes as
         `usage_signature`, references/inventory-contract.md says, and a data
         constant none) in the signature universe, grouped by source file,
         with the line that defines it in the source, the documented
         signature (with the entry's `signature_form` when it has one; of
         several entries of one name, one that lists parameters or gives a
         usage form before one that does neither, then a full one before a
         partial one, then, of two full or two partial forms, one that lists
         parameters before one that gives only a usage form, else the first)
         and, as `alternatives`, the name's other distinct forms that list
         parameters or give a usage form, then those that list neither but
         state a return type (a `return_type` neither blank nor a list of
         value names, #914), in that order: the judge compares the
         declaration with each, by its own reading rules, and reports a
         mismatch for each form that does not match, naming it as `form`. A
         form that lists no member and states no return type is never an
         alternative, and two entries that say the same thing are one form
         (a `full` label and none, a list and its items joined with `, `,
         whitespace runs, a blank `params` and none; of a blank `params` and
         none, the blank one, which claims the export takes none, whatever
         either's label, and of two that differ only by the partial label,
         the full one). The signature universe is the
         surface's `all` set plus every name on its export records, so the
         names of a Python sub-package load-coverage-inputs.py keeps out of
         `all` (excluded.nestedEntries) keep their checks, plus every name
         on its `internalDeclarations`: a name no entry point exports and no
         record names that the extraction declares in a scoped-in file, so
         a documented extra has its signature compared at its declaration.
         For a name the surface holds no record of, its surface records are
         its `internalDeclarations` entries, here and in score, though Type
         Coverage reads the export records alone. A check sits at the
         name's first surface record (one with a file before one with none
         or a blank one and, in one file, one with a line before one with
         none). A line-less record of a file another of the name's records
         gives a line, as _path reads both, is skipped (_lined_records), a
         `./src/a.py` one that sorts first by raw path beside `src/a.py` at a
         line included: it is never the check's record, never a candidate
         and never a declaration. For a name the surface records in more
         than one file, --skill-dir (the skill package) picks the record
         whose file the skill cites on a line that names it
         (validate-inventory.py's _skill_cited_files) when exactly one of
         those files is cited; otherwise the check stays at the first record
         and lists every record with a file, a skipped one aside, as
         `candidates` for the judge to read. With --skill-dir a form is also
         bound (#918) to the one
         declaration of its name its own citations name: the citations of
         the places the inventory's `at` gives its entries
         (validate-inventory.py's form_citations): on that line; on the
         next non-blank line, unless that line writes the name (another
         place of it) or, in a fenced block, is a comment (it heads the next
         declaration), and never after a table row, whose own citations are
         in its cells (the next row documents another export); in a fenced
         block, on
         the comment lines just above it; and, when the block holds no other
         place the inventory gives the name, on the block's first non-blank
         line when it is a comment and on the first non-blank line after its
         closing fence unless that line writes the name. A place where the
         inventory gives the name two forms that differ (a table row that
         documents one declaration's form and quotes another's as a
         contrast) gives none of them a citation: each is bound only by its
         other places, and a form written only there is compared as one with
         no own citation (_shared_places); two entries that say the same
         thing at one place are one form, as everywhere. A citation names a
         declaration when it cites its file with no line, or at a line or in
         an `L` range that holds a line of its span (cites_declaration):
         from its line to the line before the next declaration the surface
         records in its file, of any name, an other or internal declaration
         included, or to the end of the file when none follows (_span_end).
         So a citation of a function's body names it, and a range over two
         declarations names both. The extraction records no declaration's
         last line, so a span runs past its body, over any helper the
         surface does not record, to the next declaration it does.
         The declarations are the name's surface records with a file, a
         skipped line-less one aside, and its `otherDeclarations` (one the
         extraction records in a file no record of the name names, such as a
         same-named function a lazy re-export passes on, which no entry point
         exports), each once per file and line. A form whose citations name
         exactly one is listed in the
         check's `bound` with its index and that declaration, and the judge
         compares it with that declaration alone, whatever the check's
         location and candidates; a form whose citations name none or two,
         and a form that writes only a `return_type` (it gives no `at`), is
         compared as before, except a form (of a name that is no method's
         `{owner}.{name}`) of a name with other than one surface record that
         names a file (none, or two or more, which the check's candidates
         leave to the judge; its `otherDeclarations` do not count) whose
         citations name none and cite exactly one file, which holds no
         declaration of the name, each inside the span of one declaration
         the surface records there (a line after its first, or a range whose
         lines after its first that span holds: from its line to the line
         before the next one, or the file's end), of a name no inventory
         entry documents at the form's own places: the declaration it cites
         is one the extraction does not record, such as a function nested
         in another, since the recipes record top-level declarations alone.
         It is bound to that file as an unrecorded declaration ({"form",
         "file", "line", "signatureLine": null, "unrecorded": true}, its
         `line` that enclosing declaration's), where the judge finds the
         name's declaration in that declaration's span, so it is never
         compared with a same-named declaration in a file it does not cite
         while that span declares the name. A name with one such record
         keeps it: a form citing a call or a re-export of it elsewhere is
         compared with that one. A single-line citation at a declaration's
         first line is that declaration's, a range that reaches the spans
         of two binds nothing, one at a name's declaration or in its span is
         that name's when the form's own place documents it too (a line that
         documents two names), and one with no line binds nothing. An other
         declaration is never the planned record. It reaches the judge as
         a bound form's declaration, and as a candidate only when it is a
         declaration file that types a JavaScript record (below). With no
         form bound and no such file, the plan is the one a surface without
         `otherDeclarations` gives. A check whose record sits in a
         JavaScript file (`.js`, `.jsx`, `.mjs` or `.cjs`) also lists, as
         `candidates` beside that record, the name's declarations in a
         TypeScript declaration file (`.d.ts`, `.d.mts` or `.d.cts`), a
         surface record or an other declaration, that type it: the one
         beside the record (`src/index.d.ts` for `src/index.js`) when there
         is one, else one that types no other JavaScript declaration of the
         name, one with the record's basename first; an other declaration in
         a folder the source walk skips (classify-stale's lookup: `dist/`,
         say) is listed, beside the rest, only when the surface marks it
         `cited` (the provenance map cites it for the name) or a form's own
         citations name its file, and never for a method
         (_typed_declarations); each JavaScript candidate
         takes the one beside it. A form whose own citations name a
         JavaScript declaration, alone or with the declaration file beside
         it, is bound to the pair, listed as the bound item's `candidates`
         (_typing_pairs); one whose citations name that declaration file
         alone is bound to it alone, as any form citing one declaration. Such a
         file states the types and the optionality a caller is checked
         against, which an untyped JavaScript parameter list leaves out, so
         a form that matches either declaration is no mismatch
         (signature-comparison-rules.md, Reading a form). Each declaration
         of the name that the caption of a form's code block cites
         (validate-inventory.py's form_captions) is added to what the form
         is compared with, as the `candidates` of its `bound` item, marked
         `caption`, never in place of it (_offer_captioned, #1315); a form
         bound to an unrecorded declaration gets none. A `method` entry that
         gives an `owner` (a non-empty string) is a form of
         `{owner}.{name}` (#1088), never merged with a function of its bare
         name, and is checked under that name, with its bare name as
         `member`, only when its owner has a surface record (a documented
         extra's `internalDeclarations` entry included): the check is
         planned as its owner's would be (its record, line and candidates),
         and its forms are bound among the owner's declarations, by the
         citations of their places that name the member, which the owner's
         span holds. A `method` with no `owner` is never compared. A name
         none of whose surface records names a file (a not-located
         extraction gap, a record whose file is blank, or no record at all)
         and none of whose forms is bound gets no check, since no judge has
         a file to read: `notCompared` lists it (#1061), a method's
         `{owner}.{name}` when none of its owner's records names one. With
         --doc-errors (a Deep-tier plan, #1084) each check also carries, as
         `imports`, each import statement a fenced Python, TS/JS or untagged
         block of the skill writes that imports the name by its own name
         from a module that is not relative (`from M import ...`, on one line or
         as a parenthesized list, and `import ... { ... } from "M"`, an
         `as` alias read by the name it imports, a default or namespace
         import importing none), at its first line, and, as `members`, the
         `fields`, `properties` and `methods` each entry of the name with
         a good `at` gives, an item at a place of a form the check binds
         with that form's bound `file` and `line`, which the judge compares
         it with (in a check with no file, an item with none is left out);
         a documented name of the universe with no
         compared form but with either gets a check of its own with no
         `documented`, at the record _check_at picks (none when that
         record has no file), which `compared` never counts. A judge
         compares them with the source and returns each that differs in
         `doc_errors`. Also the
         whole documented-signature map, and each name's alternatives, for
         the fallback scan that has no surface lines yet, which leave every
         `{owner}.{name}` out: that scan's judges compare the names a file
         exports.
  score  the categories. Reads every subagent result, checks its schema,
         and computes:
           Signature Accuracy = matching / compared * 100, where compared is
             the documented signatures of the signature universe (with a
             fallback scan's exports_found) and each method's
             `{owner}.{name}` the plan holds a check of (with no --plan,
             one whose owner has a surface record, a documented extra's
             included), with --plan less each name the plan's `notCompared`
             lists, a method's included (named in `warnings`, #1061), and
             less each name whose check is at no file and whose bound forms
             are all `unrecorded` when no result reports a mismatch of it
             or an `unrecorded` item of it at a bound file (its judge had
             nothing else to compare with, so it compared nothing, or, when
             each mismatch it reports names another file, such as a private
             namesake's the body calls, another function: named in
             `warnings`, with no gap), and
             matching those no result names in a Critical
             mismatch: a wrong signature is wrong whichever set the
             denominator counts
           Type Coverage = documented types / total types * 100, where
             total types counts the names of the --surface-set set (the
             denominator set coverage-check section 2b picked) whose kind is
             a type kind (TYPE_KINDS: interface, type alias, enum and class,
             with a Rust struct counted as a class and a trait as an
             interface) and documented types those the inventory documents,
             one documented under another name of the only value a CommonJS
             module exports (`extraction.otherNames`) included;
             a name the stale-scope guard restored (#913) or the extraction
             recorded with no kind, such as an extraction gap (#1020), whose
             kind the provenance map does not give is left out and named in
             `warnings`, in place of the warning that the surface has no type
         A category with nothing to compare scores 100 (nothing documented
         is wrong) and says so in `warnings`. Each signature mismatch of a
         compared name is graded (grade()) against the documented form its
         `form` names (0, or none, the check's `documented`; n its nth
         `alternatives` entry; an index past the name's forms is listed in
         `warnings` and graded against `documented`), by that form's own
         `signature_form`. With --plan the forms are the plan's (a name whose
         forms differ from the inventory's is listed in `warnings`). Each
         becomes a record in the gap ledger's record format (gap-ledger.py append --input reads
         --gaps-output). The judge's `difference` tag alone never lowers a
         grade: the script checks the fact each one rests on.
           Low `signature-mismatch`  `difference` "parameter-name" reported
             at a file the plan offered for the name (the file it sent the
             check to, or a candidate), when that file is of a language
             whose callers cannot pass an argument by its name
             (POSITIONAL_EXTENSIONS: TS/JS, Go, Rust, Java, C, C++; never
             Python, whose positional-only parameters the script cannot see,
             nor a Vue component, whose props callers set by name)
           Info `observation`, titled `Partial signature: {name}`
             `difference` "omitted-optional" on a documented signature whose
             inventory entry is `signature_form` "partial"
           Info `observation`, titled `Annotation contradicted: {name}`
             `difference` "annotation-contradicted" (the documented return
             type is the one the body returns, the declared annotation says
             otherwise) whose facts check: the documented entry states a
             return type (a `return_type`, or the return a `documented_sig`
             writes, that is neither blank nor a list of value names:
             _states_return); `documented_sig` and `source_sig` write the
             same parameters as signature-comparison-rules.md reads them
             (_parameter_difference, below), read from the form when it
             gives no usage form and lists no parameter (#1025): one with
             no `params` writes no parameter list and claims nothing about
             parameters, so this fact holds, and a blank `params` (`""` or
             `[]`) claims the export takes none, so `()` is compared with
             `source_sig`; `evidence_line` comes after the
             declaration line (of the name's surface records at the
             mismatch's file, the closest at or before the mismatch's
             `line`, else the first; with none, the mismatch's `line`) and
             before the next surface record in that file (a bound form's
             declaration line is its bound declaration's, and each bound
             declaration counts as a surface record there; one that fails
             there holds when it does at the plan's `declarations`, the
             lines the judge read before surface.json was rebuilt, and
             each declaration the rebuilt one lists in between is nested in
             the body: _all_inside); and, with
             --source-root, that line of the file under it starts with
             `return`, or is the declaration line itself with its
             expression body after its parameters (an arrow function's
             `=> expr`, a Python `def ...: return x`). The parameters are
             read from each one's parameter group, past a decorator's, a Go
             receiver's or a C++ `operator()`'s group (a qualifier such as
             `noexcept(...)` after a group leaves it the parameter group),
             and compared by name and in order, by name alone after a `*`
             marker; by type wherever both write one, with the common
             Equivalent spellings (_type_key, which reads a type through a
             module or namespace path on one side only as the bare name it
             ends in, though it cannot see that both name one declaration),
             a documented type that names
             some members of the source's union included, and, in a TS/JS
             file, with a literal default's type for a source parameter
             that writes none; by optionality when the documented list
             states one for some member; and by the type parameters both
             write before the group. A list of bare names need not write an
             optional parameter (unless leaving it out shifts a caller's
             positions in a POSITIONAL_EXTENSIONS file), and one holding an
             ellipsis claims nothing about what it stands for, an ellipsis
             written as the value of a member with no type in a list that
             writes no type (`search(node_name=...)`) included: a bare
             ellipsis is never a value, so that member is passed, the list
             leaves out no parameter, and no member's optionality is
             compared (a call's `name=value` claims none). A keyword or
             name before the group, a default's value, a `*` or `/` marker,
             the names of `*args` and `**kwargs`, and a leading receiver the
             source writes (`self`, `cls`, `&self`, `&'a self`, `&mut self`,
             `mut self`, `this: T`) are never compared; the documented
             list's own receiver is dropped only when the source's list
             leads with one too, so a module-level
             function whose first parameter is named `self` or `cls` is read
             as a method. A signature with no group, on either side, is
             compared by the text before its return. Still refused, on the
             strict side, where the rules would read the two as one: type
             variables renamed consistently, a type alias against the type
             it names, a parameter type written as a description
             (`Pydantic BaseModel`, `Union (many)`, compared as its text),
             an overload set, a union of callables against one
             callable returning the union, a module path inside a type
             read as one text (a callable's arrow), a `typing.`,
             `collections.abc.` or `React.` prefix aside, or written with
             `::` (Rust's `std::path::PathBuf`), a call example's `name=value`
             (read as a default, so its list claims to be complete; a
             `name=...` aside, above) or
             positional literal (`RecursiveSplitter(512)`, read as a name),
             a call's `*items` or `**mapping` argument (read as a `*args`
             or `**kwargs` the source must declare, so `Settings(**config)`
             against `__init__(self, host, port)` differs),
             two module paths to one declaration (`a.Foo` against `b.Foo`),
             a destructured parameter (compared as one name, so the order of
             its properties and the ones it leaves out count), a parameter
             in another language's order (Go's `id string`, C's `int n`,
             read as one name), and a `;`-joined text, read as written. Its
             remediation changes nothing in the skill: the annotation is
             reported upstream. A tagged mismatch whose facts do not check is
             graded as an untagged one, and `warnings` names the fact that
             failed
           Critical `signature-mismatch`  every other mismatch
         A mismatch's `file` (normalized: `/` separated, no `./`) is the file
         it is graded and recorded at (the gap's Source) when the plan
         offered that file for the name: the file of its check or one of the
         check's candidates, read from --plan, else every file the surface
         records for the name. Any other `file` is listed in `warnings`, and
         the result's `file` stands, as it does when there is none. With
         none, though, a `line` that is the line of exactly one of the
         declarations the plan offered the form, in a file other than the
         result's, says which file the mismatch is of: it is read as if it
         named that file, with a warning (_files_by_line), unless the
         result's file holds a declaration of the name at that line, the
         judge listed one there in `unrecorded`, another mismatch of the
         form is already at that file, or its grade could get worse
         there. One left in the result's file so, or since two other files
         hold one at that line, is never read as a second report of the
         declaration it is recorded at. A
         mismatch of a form the plan bound (`bound`, #918) is taken at its
         bound declaration's file and line instead, whatever file the judge
         names (at one of the bound item's `candidates` when the judge names
         its file, at its line: a JavaScript declaration and the declaration
         file that types it, #1354, or one a caption cites, #1315; a
         method's at the judge's file and
         `line`, the member's,
         since its bound declaration is its owner's, and an unrecorded
         declaration's at the judge's `line` when the judge names its file,
         the line it found the declaration at), and a judge that names
         another one (or none, from a group in
         another file) is listed in `warnings`; the declaration joins no
         name, set or count, and the gap's title and form index are the
         form's as for any other mismatch. A method's mismatch whose `file`
         holds no declaration of its owner, bound or offered, is the
         member's own (a Go method of its receiver type in another file, a
         base class, an object owner's class): it is taken at that file and
         the judge's `line`, bound or not, with no warning. Results
         that report one declaration (name, file and line) more than once
         keep its most severe grade: Critical, then Low, then Info. Of the
         mismatches of one unbound form of a check that offered several
         files, or of a form bound with `candidates`, or of one bound to an
         unrecorded declaration but those the judge gives in that one's file
         or at a line it lists there in `unrecorded`, the least severe stands
         (the closest candidate), the first by
         file and line on a tie, one only a caption offered last, whatever text the judge wrote the form in at
         each (a declaration reported twice against the form, in two texts,
         keeps its most severe grade first; a text that quotes no form of a
         name with several stands apart): one documented form, one gap. Each form's mismatch
         stands on its own (each usage of a `usage_signature` list too: the
         mismatch's `documented_sig` is part of the declaration's key, and
         the least severe is kept per usage, the one it quotes), and
         a gap of a name with several forms names its form, counted from 1,
         in its title (`Signature mismatch: {name} (form n of m)`) and its
         Issue. For such a name the form's own label lowers a grade only when
         the mismatch's `documented_sig` is that form's text (whitespace runs
         as one, outer parentheses off, a list joined, a name or a dotted
         receiver before the parameters left off, a usage's dotted receiver
         or bare leading `.` left off its called name, and a blank or absent
         `params` read as `()` for a form with no usage form): otherwise the
         mismatch is graded against the form it quotes, which `warnings`
         names, or, when it quotes none, stays at the form its `form` names
         (that form's title, Issue and bound declaration, #919) and is graded
         as a full form, which `warnings` says when that form is not
         `documented` or is partial. A Low or an Info mismatch still counts
         as matching. A mismatch a result reports for any
         other name (one the skill does not document, or the surface lacks)
         is listed in `warnings` instead, and no gap.
         Each result's `undecided` items (#1021: a reading
         signature-comparison-rules.md leaves open that the result rests
         on) go into the output's `undecided`, once each, in result order,
         for reconcile-coverage.py render's Borderline Calls; they grade
         nothing, so a malformed one is dropped and listed in `warnings`,
         never a schema breach.
         Each result's `doc_errors` items (#1084: an import path or a type
         member the skill documents otherwise than the source, which a
         Deep-tier judge finds from a check's `imports` and `members`)
         become Info `observation` records titled `Not checked by script:
         {name}`, after the mismatch records, one per name and `at` (the
         documenting line, its Source), in result order, each item's
         `issue` and `source` in its Issue, joined with `; `. An item that
         is no object, leaves `name`, `at`, `source` or `issue` blank, or
         gives an `at` that is no `<path>:<line>` or, with --plan, one no
         `imports` or `members` item of that name's check gives (without
         --plan, of a name the skill does not document) grades nothing,
         so it is dropped and listed in `warnings`, never a schema breach.
         Signature Accuracy and Type Coverage never read them.

Inputs, all files in the run folder:
  --inventory  the validated inventory validate-inventory.py wrote (--output)
  --surface    load-coverage-inputs.py surface output: `exports[]` (name,
               kind, file, line, signatureLine), the name `sets` and
               `otherDeclarations` (the same fields; a declaration plan may
               bind a form to, never a name it compares or counts) and
               `internalDeclarations` (the same fields; the records plan
               and score read for a name with no export record, such as a
               documented extra, never a name Type Coverage counts);
               --surface-set picks the set (default "all") score's Type
               Coverage counts, while plan and Signature Accuracy compare
               the signature universe whichever set it picks
  --results    a subagent result, as the subagent returned it (a wrapping
               markdown fence is stripped), repeatable; with --plan, one
               per `batches[]` entry, in batch order (#1188). One object,
               or a list of them:
                 {"file": "<source file>",
                  "exports_found": ["..."],     (fallback scan only)
                  "types_found": ["..."],       (fallback scan only)
                  "signature_mismatches": [
                    {"name", "line", "source_sig", "documented_sig", "issue",
                     "difference", "file", "evidence_line", "form"}],
                  "undecided": [{"export", "at", "rule", "reading",
                                 "other_gap"}],
                  "doc_errors": [{"name", "at", "source", "issue"}],
                  "unrecorded": [{"name", "file", "line"}]}
                                      (difference optional: one of
                                       DIFFERENCES, absent or null for none;
                                       file optional: the candidate the
                                       mismatch was found at, a non-empty
                                       string, absent or null for the
                                       result's `file`; evidence_line, the
                                       body line that returns the documented
                                       type, an integer from 1, required
                                       with "annotation-contradicted" and
                                       refused with any other difference;
                                       form optional: the index of the
                                       documented form the mismatch is
                                       reported for, an integer from 0
                                       (`documented`; n the check's nth
                                       `alternatives` entry), absent or null
                                       for 0)
                                      (undecided optional, #1021: each
                                       reading the rules leave open that
                                       the result rests on, checked as
                                       validate-inventory.py checks an
                                       inventory's, a malformed item
                                       dropped with a warning: absent or
                                       null for none)
                                      (unrecorded optional: each
                                       declaration of a check's name the
                                       judge found in the span of a bound
                                       `unrecorded` declaration, matching or
                                       not, at that `file` and the line it
                                       found it at, a malformed item or one
                                       at a file no form of its name is
                                       bound in dropped with a warning:
                                       absent or null for none)
                                      (doc_errors optional, #1084: each
                                       import or member a check's `imports`
                                       or `members` gives that differs from
                                       the source, at that item's `at`, a
                                       malformed item dropped with a
                                       warning: absent or null for none)
  --skill-dir  plan only: the skill package under test (the folder that
               holds SKILL.md), whose citations pick the declaration of a
               name the surface records in several files, and bind each form
               whose own citations name one declaration of its name to it
  --doc-errors  plan only, with --skill-dir (a Deep-tier plan, #1084): each
               check also carries the skill's import lines of its name and
               its entries' documented members, and a documented name with
               no compared form but with either gets a check of its own when
               a surface record of it names a file, which `compared` never
               counts
  --plan       score only: the plan's output, whose checks name the files a
               mismatch of each name may be recorded at and the declaration
               each bound form's mismatch is taken at, and whose
               `notCompared` lists the names with a documented signature it
               gave no check, which Signature Accuracy leaves out; a plan
               built over a surface (`overSurface`) also has Signature
               Accuracy leave out each name of the --surface it holds no
               check for, one the surface gained after the plan (the
               provenance-fold rerun rebuilds surface.json), which no judge
               compared, and keep each name it holds a check of that the
               rebuilt surface lost, which its judge did compare, graded at
               the lines the plan gives, never the rebuilt surface's
  --source-root  score only: the local source tree the judges read (a
               drifted workspace included), where an annotation-contradicted
               mismatch's `evidence_line` is checked in its file

Rounding is compute-score.py's (JS-compatible half-up, two decimals).

Usage:
  uv run score-signatures.py plan --inventory <file> [--surface <file>] [--skill-dir <dir> [--doc-errors]] \\
      [--output <file>]
  uv run score-signatures.py score --inventory <file> --surface <file> [--surface-set <set>] [--plan <file>] \\
      [--source-root <dir>] --results <file> [--results <file> ...] [--output <file>] [--gaps-output <file>]

Output (stdout; --gaps-output writes the records; with --output, plan and
score write their result to that file and print only its summary):
  plan:  {"compared": N, "files": [{"file", "checks": [{"name", "member"
          (a method's check alone: its bare name, `name` being
          `{owner}.{member}`), "line",
          "signatureLine", "documented": {...}, "alternatives": [{...}]
          (only when the name has another form that lists members or
          states a return type),
          "candidates": [{"file", "line", "signatureLine"}] (only when the
          citation does not settle the declaration, or when a declaration
          file types a JavaScript record), "bound": [{"form",
          "file", "line", "signatureLine", "candidates": [{"file", "line",
          "signatureLine"}] (only for a JavaScript declaration and the
          declaration file beside it, the pair, or with each declaration a
          caption of the form cites, which has "caption": true)}] (only when a form's own
          citations name one declaration of the name, or a JavaScript one
          with that declaration file, or a caption of it cites one the form
          was not compared with), "imports": [{"at",
          "statement"}], "members": [{"at", "fields", "properties",
          "methods", "file", "line" (only when `at` is a place of a bound
          form: its bound declaration)}] (with --doc-errors, only when the
          name has one)}]}],
          "batches": [{"files": [the files[] entries' files], "checks":
          the number of their checks}] (the batches one judge each takes,
          #1188: the files[] entries in order, the entry "" and an entry
          of more than 25 checks each alone, any other joining the open
          batch unless it already holds 10 files or would pass 25 checks;
          [] with no files[]),
          "notCompared": [the names with a documented signature given no
          check, sorted],
          "citedFiles": {name: [the files the citations and captions of its
          places give]} (only for a name no record of which names a file and
          that has a bound form),
          "overSurface": true when --surface was given, so each name
          with a documented signature in its universe has a check or a
          `notCompared` entry (false for the fallback scan's maps),
          "declarations": [{"name", "file", "line"}] (only over a surface
          whose `denominator.rebuild` says surface.json is written again:
          each export record and, with "internal": true, each internal
          declaration of a file a check names, its own, its candidates'
          or its bound forms', where score grades a name the rebuilt
          surface lost and checks an annotation-contradicted mismatch
          again; one line each with --output),
          "documentedSignatures": {...}, "documentedAlternatives": {name:
          [{...}], for each name with alternatives}}
         or, with --output, the summary {"compared": N, "files": the
         number of files[] entries, "checks": the number of checks,
         "batches": the number of batches, "documented": the number of
         documentedSignatures entries, "output": the --output path,
         "judgeFiles": [each batch's file, below, or null for one not
         written], "warnings": [one for each batch file not written, and
         one for each old file, below, not removed]}. With --output,
         plan also writes each batch's file beside it, `judge-<n>.json`,
         <n> from 1 as coverage-check.md section 2 numbers
         `signatures-<n>.txt`: a JSON list of that
         batch's files[] entries, unchanged, the entry "" alone in its own,
         which its judge reads. It removes each `judge-<n>.json` there
         whose <n> the plan no longer has, and every `signatures-<n>.txt`,
         a judge's answer to an earlier plan, and no other file: a link of
         such a name is removed and never followed, a folder is left. Each
         batch file is written to a temporary name and moved onto its
         name, so a link, a hard link or a FIFO of that name is replaced,
         never written through, and the plan itself is never one. A batch file it cannot
         write (a folder has its name, or on Windows a read-only file), or
         an old file it cannot remove, is a warning, never an error: the
         step gives that batch's judge its entries in its prompt instead,
         and saves a judge's answer over an old one that is still there
         `line` and `signatureLine` are null on a check, a candidate or a
         `bound` entry whose surface record has no line: a name read by eye
         alone in its file, whose per-file result lists names only, or a
         record with no file. The judge finds a declaration that has a file
         in that `file` and gives its mismatch the line it found there
         (#1022). A check whose record has no file has a bound form and
         sits under the `files[]` entry "", which names no file to read: a
         judge compares only its `bound` forms, each at its bound
         declaration, and its `imports` and `members`, each `members` item
         at the bound declaration it gives (plan leaves out one with none),
         and gives its result the first check's first `bound` file as
         `file`, which score refuses blank.
         A name that no surface record locates in a file and none of whose
         forms is bound gets no check (#1061): `notCompared` lists it, and
         score with --plan leaves it out of Signature Accuracy and names it
         in `warnings`. With --doc-errors a documented name with no
         compared form but with `imports` or `members` and a surface record
         that names a file has a check of its own, holding only those
         beside its `name`, `line`, `signatureLine` and any `candidates`:
         the summary's `checks` counts it, and `compared` never does.
  score: {"valid": true, "signatureAccuracy", "matchingSignatures",
          "totalDocumented", "comparedNames": [the names compared],
          "typeCoverage", "documentedTypes", "totalTypes",
          "missingTypes": [...], "mismatches": [{"name", "file", "line",
          "source_sig", "documented_sig", "issue", "difference" (null for
          none), "evidence_line" (with "annotation-contradicted" alone),
          "severity" (Critical, Low or Info)}], "gapRecords": [...],
          "warnings": [...], "undecided": [each result's items, once each,
          in result order]}
         or, with --output, the summary: each of those fields as the file
         gives it, a list as its length, and "output": the --output path
         (#1063); --gaps-output alone still prints the whole result
         or {"valid": false, "violations": [...]} when a result breaks the
         schema, with --output or without it, or, with --plan, when a
         batch's response leaves out a file the batch was given (#1188):
         the <n>th --results file is the response of the plan's
         `batches[<n>]`, <n> counted from 1 as coverage-check.md §2
         numbers `signatures-<n>.txt`, and each file of the batch no object
         of that response names is one violation naming `batches[<n>]`,
         the path given at its position and the file. A batch with no
         --results file at its position leaves out each of its files, and
         a --results file past the last batch is one violation naming it.
         The entry "" is named by an object that names its first check's
         first `bound` file, the `file` its judge gives. A response that
         breaks the schema gets its schema violations alone and every
         other batch is still checked, so one exit 2 lists both kinds; a
         plan whose batches[] is empty (the fallback scan's) checks nothing

Exit codes:
  0  the result was printed
  1  an input file cannot be read or is not the JSON it should be (a
     --plan with no `batches` list of file lists included), the
     surface has no --surface-set set, the --skill-dir folder holds no
     readable SKILL.md, --doc-errors is given without --skill-dir, or the
     --source-root folder does not exist
  2  a subagent result breaks the schema, or, with --plan, a batch's
     result leaves out a file the batch was given, a batch has no
     --results file or a --results file has no batch (violations[] names
     each breach; nothing is written to --output or --gaps-output)
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import re
import sys
from pathlib import Path, PurePosixPath

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

# Surface kinds that count toward total_types. A Rust struct is a class and a
# trait an interface; `type` is a type alias.
TYPE_KINDS = frozenset({"interface", "type", "enum", "class", "struct", "trait"})
# A plan's batch, which one judge takes (#1188): at most BATCH_FILES `files[]` entries and BATCH_CHECKS checks, an
# entry of more checks alone (batches).
BATCH_CHECKS = 25
BATCH_FILES = 10
# The batch file of batch <n> that plan writes beside --output, <n> from 1 with no leading zero, as coverage-check.md
# section 2 numbers the batches' `signatures-<n>.txt`.
JUDGE_FILE = re.compile(r"judge-([1-9][0-9]*)\.json")
# The answer of batch <n>'s judge, which the judge or the step writes there. One plan finds is another plan's.
ANSWER_FILE = re.compile(r"signatures-([1-9][0-9]*)\.txt")
MISMATCH_FIELDS = ("name", "line", "source_sig", "documented_sig", "issue")
# The optional `difference` a judge tags a mismatch with, defined in
# references/signature-comparison-rules.md (Difference tags): only the
# parameter names differ, only members the documented form leaves out that
# the source marks optional, or only a return annotation the body contradicts
# (the body returns the documented type at the mismatch's `evidence_line`).
DIFFERENCES = ("parameter-name", "omitted-optional", "annotation-contradicted")
CONTRADICTED = "annotation-contradicted"
# grade()'s default: an annotation-contradicted mismatch whose facts no one checked stays Critical.
UNCHECKED = "its facts were not checked"
# A body line that returns starts with the `return` keyword. The declaration
# line itself returns when its expression body follows its parameters: an
# arrow function assigned with `=` or `export default` (`=> expr`, not a
# `{` block), or a Python `def ...: return x`. A `type` alias's arrow is a type.
RETURN_START_RE = re.compile(r"return(?![\w$])")
ARROW_OPENER_RE = re.compile(r"(?:=|\bdefault)\s*(?:async\s*)?(?:<[^()]*>\s*)?\(")
ARROW_BODY_RE = re.compile(r"\s*(?::[^=]*)?=>\s*[^\s{]")
PYTHON_DEF_RE = re.compile(r"(?:async\s+)?def\s+\w+\s*\(")
PYTHON_BODY_RE = re.compile(r"\s*(?:->[^:]*)?:\s*return(?![\w$])")
TYPE_DECLARATION_RE = re.compile(r"(?:export\s+)?(?:declare\s+)?type\s")
# Where a signature's return type starts, with no parenthesized parameters.
RETURN_ARROW_RE = re.compile(r"->|=>|→")
# A name, or a dotted receiver and name, before a signature's parameter group (`run_pipeline(`, `coco.default_env(`):
# a mismatch's `documented_sig` may write it where the form writes only the parameters (_quotes).
LEADING_NAME_RE = re.compile(r"^[A-Za-z_$][\w$]*(?:\s*\.\s*[A-Za-z_$][\w$]*)*\s*(?=\()")
# The dotted receiver before a usage's called name (`coco.` in `coco.default_env()`), or one bare leading `.` (`.` in
# `.prune_system(graph=True)`, kept as its receiver by inventory-contract.md, #1073), never a run of dots such as a
# spread's `...`: a mismatch's `documented_sig` may write the call without it (_quotes). Only that leading `.` stands
# without a name, so a usage of many spaced dots is read in linear time.
CALL_RECEIVER_RE = re.compile(r"^(?:\.\s*)?(?:[A-Za-z_$][\w$]*\s*\.\s*)*(?=[A-Za-z_$][\w$]*\s*\()")
# The prefixes a type is compared without, as signature-comparison-rules.md's Equivalent spellings reads a name
# with or without one: `typing.List[int]` is `List[int]`, `React.ReactNode` is `ReactNode`. They are dropped
# wherever they stand, in a type read as one text (a callable's arrow) too; any other module path is read only on
# a type's own name, against the bare name it ends in (_names_match).
TYPE_PREFIX_RE = re.compile(r"(?<![\w.$])(?:typing|collections\.abc|React)\.")
# The `typing` names Equivalent spellings reads as the builtins they alias.
TYPING_ALIASES = {"List": "list", "Dict": "dict", "Tuple": "tuple", "Set": "set", "FrozenSet": "frozenset",
                  "Type": "type"}
# A quoted forward reference (`"Node"`), read as the type it quotes.
FORWARD_REFERENCE_RE = re.compile(r"(['\"])([A-Za-z_][^'\"]*)\1")
# The name a type starts with, before its type arguments (`dict[str, Any]`, `Promise<T>`).
TYPE_NAME_RE = re.compile(r"[A-Za-z_$][\w.$]*")
# A type's name written through a module or namespace path (`environment.Environment`, `z.ZodType`), its final
# name the group: Equivalent spellings reads the name with or without the path (_final_name).
DOTTED_NAME_RE = re.compile(r"(?:[A-Za-z_$][\w$]*\.)+([A-Za-z_$][\w$]*)")
# A string written in single or double quotes, its text the second group (_value).
STRING_VALUE_RE = re.compile(r"(['\"])([^'\"]*)\1")
# A Rust lifetime's `'a`, followed by whitespace, `,`, `>`, `+`, `)` or the end (_lifetime says where it stands).
LIFETIME_RE = re.compile(r"'[A-Za-z_]\w*(?=[\s,>+)]|$)")
# Each closing bracket and the opening one it closes (_levels: a `>` closes only a `<`).
CLOSERS = {")": "(", "]": "[", "}": "{"}
OPENERS = {"(": ")", "[": "]", "{": "}", "<": ">"}
# A group a decorator or a Java annotation writes: the text before it ends with `@name`.
DECORATED_RE = re.compile(r"@[\w.$]+\s*$")
# What follows a prefix group: another `(` with no space between (C++ `operator()(int x)`), or a name and a `(`
# after whitespace (a Go receiver, `func (s *Server) Start(port int)`), the name no C or C++ qualifier that takes
# arguments after a parameter group (`f(int x) noexcept(true)`).
PREFIX_GROUP_RE = re.compile(r"\(|\s+(?!(?:noexcept|throw|__attribute__|requires|decltype)\b)[A-Za-z_$][\w$]*\s*\(")
# A receiver a method's parameter list may lead with: Python's `self` and `cls`, Rust's `self`, `&self`,
# `&mut self` and `mut self` (with a lifetime too, `&'a self`), and TS's `this: T` (_parameter_difference).
RECEIVER_RE = re.compile(r"self|cls|this|mut self|&(?:'\w+ )?(?:mut )?self")
# An ellipsis item, standing for parameters a form does not show (a TS/JS rest `...name` is none).
ELLIPSES = ("...", "…")
# The TS/JS source files, where a parameter with no type and a literal default has that literal's type.
TS_JS_EXTENSIONS = frozenset({".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs"})
# The JavaScript source files a package may type in a TypeScript declaration file (_typed_declarations), and the
# endings of such a file: `src/index.d.ts` types `src/index.js`, `index.d.mts` types `index.mjs`.
JS_EXTENSIONS = frozenset({".js", ".jsx", ".mjs", ".cjs"})
TYPE_DECLARATION_ENDINGS = (".d.ts", ".d.mts", ".d.cts")
# A literal default's type (signature-comparison-rules.md, Annotations): a bigint, a number, a string or template
# literal, a boolean.
LITERAL_TYPES = (
    (re.compile(r"[-+]?(?:0[xob][\da-f_]+|\d[\d_]*)n", re.I), "bigint"),
    (re.compile(r"[-+]?(?:0[xob][\da-f_]+|(?:\d[\d_]*(?:\.[\d_]*)?|\.\d[\d_]*)(?:e[-+]?\d+)?)", re.I), "number"),
    (re.compile(r"(['\"`]).*\1", re.S), "string"),
    (re.compile(r"true|false"), "boolean"),
)
# Source files of the languages with no keyword arguments, where a caller
# never writes a parameter's name: TS/JS, Go, Rust, Java, C and C++. Not
# Python, which has keyword arguments (the script cannot see which
# parameters a caller must pass by position), nor Kotlin, C#, Swift or
# Scala, which name arguments at the call, nor a Vue component, whose
# documented parameters are props callers set by name.
POSITIONAL_EXTENSIONS = frozenset({".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs", ".go", ".rs",
                                   ".java", ".c", ".h", ".cc", ".cpp", ".cxx", ".hpp"})
# The builtin type names that start lowercase, by the source files of their language: Python, TS/JS (and the
# script of a .vue, .svelte or .astro file), Go, Rust, the C family (Java, C, C++) and C#. A parenthesized,
# bracketed or braced list of lowercase names writes a return type when one of them is a type name of the file's
# language (`(str, int)`, Go's `(int, error)`, `[string, number]`), else names of values, which state none
# (signature-comparison-rules.md, Annotations; _states_return). A file of a language with no table, or none,
# checks the names of every table (ALL_LOWERCASE_TYPES).
LOWERCASE_TYPES = {extension: names for extensions, names in (
    ((".py", ".pyi"), frozenset({"str", "int", "float", "complex", "bool", "bytes", "bytearray", "memoryview", "list",
                                 "dict", "set", "frozenset", "tuple", "object", "type", "range", "slice"})),
    ((*TS_JS_EXTENSIONS, ".vue", ".svelte", ".astro"),
     frozenset({"string", "number", "boolean", "bigint", "symbol", "object", "any", "unknown", "never", "void",
                "undefined", "null"})),
    ((".go",), frozenset({"bool", "byte", "rune", "string", "error", "any", "comparable", "int", "int8", "int16",
                          "int32", "int64", "uint", "uint8", "uint16", "uint32", "uint64", "uintptr", "float32",
                          "float64", "complex64", "complex128"})),
    ((".rs",), frozenset({"bool", "char", "str", "i8", "i16", "i32", "i64", "i128", "isize", "u8", "u16", "u32",
                          "u64", "u128", "usize", "f32", "f64"})),
    ((".java", ".c", ".h", ".cc", ".cpp", ".cxx", ".hpp"),
     frozenset({"int", "long", "short", "char", "float", "double", "void", "bool", "boolean", "byte", "string",
                "object"})),
    ((".cs",), frozenset({"bool", "byte", "sbyte", "char", "decimal", "double", "float", "int", "uint", "nint",
                          "nuint", "long", "ulong", "short", "ushort", "object", "string", "dynamic", "void"})),
) for extension in extensions}
ALL_LOWERCASE_TYPES = frozenset().union(*LOWERCASE_TYPES.values())
# A list of value names (_states_return): its brackets, and a bare name that starts lowercase.
VALUE_LIST_BRACKETS = {"(": ")", "[": "]", "{": "}"}
VALUE_NAME_RE = re.compile(r"[a-z][\w$]*", re.ASCII)
# The grades of a mismatch, most severe first: one declaration reported
# twice keeps the most severe.
GRADES = ("Critical", "Low", "Info")
# A Deep-tier plan's checks (#1084, plan --doc-errors): the keys of an inventory entry that document a name's members,
# which a check's `members` carries, and the start of each import statement a fenced block of the skill writes, which
# its `imports` carries: Python's `from M import ...` (the module, the rest) and TS/JS's `import`, whose named list
# `import ... { ... } from "M"` gives the names it imports (the list, the specifier) and whose specifier ends it.
MEMBER_KEYS = ("fields", "properties", "methods")
PY_FROM_IMPORT_RE = re.compile(r"[ \t]*from[ \t]+([\w.]+)[ \t]+import(?![\w$])(.*)")
JS_IMPORT_START_RE = re.compile(r"[ \t]*import(?=[\s{]|$)")
JS_NAMED_IMPORT_RE = re.compile(
    r"[ \t]*import\s+(?:type\s+)?(?:[A-Za-z_$][\w$]*\s*,\s*)?\{([^{}]*)\}\s*from\s*(['\"])([^'\"\n]*)\2\s*;?")
JS_SPECIFIER_RE = re.compile(r"(?<![\w$])from\s*(['\"])[^'\"\n]*\1")
IMPORTED_NAME_RE = re.compile(r"[A-Za-z_$][\w$]*")
# A judge's `doc_errors` item (#1084): an import path or a type member the skill documents otherwise than the source.
DOC_ERROR_FIELDS = ("name", "at", "source", "issue")
DOC_ERROR_REMEDIATION = "Correct the documentation to match the source; no script checks this."

_INVENTORY_MODULE = None


def _inventory():
    """validate-inventory.py beside this script: the fence rule lives there."""
    global _INVENTORY_MODULE
    if _INVENTORY_MODULE is None:
        sibling = Path(__file__).resolve().parent / "validate-inventory.py"
        spec = importlib.util.spec_from_file_location("skf_validate_inventory", sibling)
        if spec is None or spec.loader is None or not sibling.is_file():
            raise ImportError(f"validate-inventory.py not found beside {Path(__file__).name}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _INVENTORY_MODULE = module
    return _INVENTORY_MODULE


_LOOKUP_MODULE = None


def _lookup():
    """The module's skf-verify-provenance-completeness.py (bmod-skf/scripts,
    as load-coverage-inputs.py finds it): its lookup_skips_declaration says
    which folders classify-stale's lookup never reads."""
    global _LOOKUP_MODULE
    if _LOOKUP_MODULE is None:
        shared = Path(__file__).resolve().parent.parent.parent / "bmod-skf" / "scripts"
        path = shared / "skf-verify-provenance-completeness.py"
        spec = importlib.util.spec_from_file_location("skf_verify_provenance_completeness", path)
        if spec is None or spec.loader is None or not path.is_file():
            raise ImportError(f"skf-verify-provenance-completeness.py not found in {shared}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _LOOKUP_MODULE = module
    return _LOOKUP_MODULE


class InputError(Exception):
    """An input file that cannot be read, or is not the JSON it should be."""


def round2(value: float) -> float:
    """Round to 2 decimals with JS-compatible half-up rounding (matches compute-score.py)."""
    return math.floor(value * 100 + 0.5) / 100


def _read_text(path: str, flag: str) -> str:
    try:
        return Path(path).read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {flag} {path}: {exc}") from exc


def _read_json(path: str, flag: str):
    try:
        return json.loads(_read_text(path, flag))
    except json.JSONDecodeError as exc:
        raise InputError(f"{flag} {path} is not JSON: {exc.msg}") from exc


# --------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------


def load_inventory(path: str) -> list[dict]:
    data = _read_json(path, "--inventory")
    if isinstance(data, dict) and isinstance(data.get("inventory"), dict):
        data = data["inventory"]  # validate-inventory.py's whole result
    if not isinstance(data, dict) or not isinstance(data.get("exports"), list):
        raise InputError(f"--inventory {path} holds no `exports` list")
    return [e for e in data["exports"] if isinstance(e, dict)]


def load_other_names(path: str) -> tuple[dict[str, list[str]] | None, list[str] | None]:
    """A surface's `extraction.otherNames` and its `members`, None for each one it does not give."""
    extraction = _read_json(path, "--surface").get("extraction")
    extraction = extraction if isinstance(extraction, dict) else {}
    return extraction.get("otherNames"), extraction.get("members")


def load_surface(path: str, surface_set: str) -> tuple[list[str], list[dict], list[str]]:
    """(the chosen name set, every surface export record, the `all` set)."""
    data = _read_json(path, "--surface")
    sets = data.get("sets") if isinstance(data, dict) else None

    def name_set(key: str) -> list[str]:
        names = sets.get(key) if isinstance(sets, dict) else None
        if not isinstance(names, list):
            raise InputError(f"--surface {path} has no name set `{key}`")
        return [n for n in names if isinstance(n, str) and n]

    exports = data.get("exports") if isinstance(data.get("exports"), list) else []
    return name_set(surface_set), [e for e in exports if isinstance(e, dict)], name_set("all")


def load_other_declarations(path: str) -> list[dict]:
    """The surface's `otherDeclarations` (#918): each declaration of a
    surface name, in a file none of its records names, that the extraction
    records and no entry point exports, which plan may bind a form to. Each
    one with a name and a file; [] when the surface has none (an older
    surface included) or writes null, which it does when no runner
    extraction looked for them (#1026)."""
    data = _read_json(path, "--surface")
    items = data.get("otherDeclarations") if isinstance(data, dict) else None
    return [d for d in (items if isinstance(items, list) else [])
            if isinstance(d, dict) and isinstance(d.get("name"), str) and d["name"] and _record_file(d)]


def load_internal_declarations(path: str) -> list[dict]:
    """The surface's `internalDeclarations`: each declaration the extraction
    records, in a scoped-in file, of a name no entry point exports and no
    surface record names, which plan and score read as the records of a
    documented extra. Each one with a name and a file; [] when the surface
    has none (an older surface included), writes null (no runner extraction
    looked for them) or writes no list."""
    data = _read_json(path, "--surface")
    items = data.get("internalDeclarations") if isinstance(data, dict) else None
    return [d for d in (items if isinstance(items, list) else [])
            if isinstance(d, dict) and isinstance(d.get("name"), str) and d["name"] and _record_file(d)]


def load_plan(path: str) -> dict[str, list[str]]:
    """{name: the files plan offered its check at, the planned one first,
    then its candidates'} from plan's output."""
    data = _read_json(path, "--plan")
    groups = data.get("files") if isinstance(data, dict) else None
    if not isinstance(groups, list):
        raise InputError(f"--plan {path} is not score-signatures.py plan output (no `files` list)")
    offered: dict[str, list[str]] = {}
    for group in groups:
        checks = group.get("checks") if isinstance(group, dict) else None
        for check in checks if isinstance(checks, list) else []:
            if not (isinstance(check, dict) and isinstance(check.get("name"), str)):
                continue
            files = [str(group.get("file") or "")]
            candidates = check.get("candidates")
            for candidate in candidates if isinstance(candidates, list) else []:
                file = candidate.get("file") if isinstance(candidate, dict) else None
                if isinstance(file, str) and file.strip() and file not in files:
                    files.append(file)
            offered[check["name"]] = files
    return offered


def load_plan_forms(path: str) -> dict[str, list[dict]]:
    """{name: the documented forms plan offered it, `documented` first, then
    its `alternatives`} from plan's output: its documentedSignatures and
    documentedAlternatives maps (the fallback scan's), then each check's."""
    data = _read_json(path, "--plan")
    data = data if isinstance(data, dict) else {}
    signatures, alternatives = data.get("documentedSignatures"), data.get("documentedAlternatives")
    alternatives = alternatives if isinstance(alternatives, dict) else {}
    pairs = [(n, d, alternatives.get(n)) for n, d in (signatures.items() if isinstance(signatures, dict) else [])]
    for group in data.get("files") if isinstance(data.get("files"), list) else []:
        checks = group.get("checks") if isinstance(group, dict) else None
        pairs += [(c.get("name"), c.get("documented"), c.get("alternatives"))
                  for c in (checks if isinstance(checks, list) else []) if isinstance(c, dict)]
    forms: dict[str, list[dict]] = {}
    for name, documented, others in pairs:
        if isinstance(name, str) and isinstance(documented, dict):
            forms[name] = [documented, *(f for f in (others if isinstance(others, list) else []) if isinstance(f, dict))]
    return forms


def load_plan_bound(path: str) -> dict[str, dict[int, dict]]:
    """{name: {form index: the declaration plan bound that form to, {"file",
    "line"}, with "unrecorded": true for one the extraction does not record
    (_unrecorded_place), and "candidates": [{"file", "line"}] for a
    JavaScript declaration bound with the declaration file that types it
    (_typing_pairs) or for a form whose caption cites a declaration, each
    one it added with "caption": true (_offer_captioned), the item of a form
    no citation binds then being the check's location}} from each check's
    `bound` (#918); a name
    with none is left out, and so is an item with no form index or no
    file, and a candidate with no file."""
    data = _read_json(path, "--plan")
    groups = data.get("files") if isinstance(data, dict) else None
    bound: dict[str, dict[int, dict]] = {}
    for group in groups if isinstance(groups, list) else []:
        checks = group.get("checks") if isinstance(group, dict) else None
        for check in checks if isinstance(checks, list) else []:
            items = check.get("bound") if isinstance(check, dict) and isinstance(check.get("name"), str) else None
            for item in items if isinstance(items, list) else []:
                form = item.get("form") if isinstance(item, dict) else None
                if isinstance(form, int) and not isinstance(form, bool) and form >= 0 and _record_file(item):
                    pair = [{"file": _record_file(c), "line": c.get("line"),
                             **({"caption": True} if c.get("caption") is True else {})}
                            for c in (item.get("candidates") if isinstance(item.get("candidates"), list) else [])
                            if isinstance(c, dict) and _record_file(c)]
                    bound.setdefault(check["name"], {})[form] = {
                        "file": _record_file(item), "line": item.get("line"),
                        **({"unrecorded": True} if item.get("unrecorded") is True else {}),
                        **({"candidates": pair} if pair else {})}
    return bound


def load_plan_over_surface(path: str) -> bool:
    """Whether plan was built over a surface (its `overSurface`), so a name
    it holds no check for was not on that surface; false for a plan with
    no such key, which an older plan is."""
    data = _read_json(path, "--plan")
    return isinstance(data, dict) and data.get("overSurface") is True


def load_plan_declarations(path: str) -> list[dict] | None:
    """[{"name", "file", "line"}] of the surface plan was built over: its
    `declarations` (an internal one with `internal` true), None for a plan
    with none (a surface not marked for a rebuild, an older plan)."""
    data = _read_json(path, "--plan")
    if isinstance(data, dict) and isinstance(data.get("declarations"), list):
        return [d for d in data["declarations"] if isinstance(d, dict)]
    return None


def load_plan_places(path: str) -> list[dict]:
    """[{"name", "file", "line"}] of the declarations plan offered each check
    at: its location, then its candidates'. They leave out a name the skill
    does not document."""
    data = _read_json(path, "--plan")
    data = data if isinstance(data, dict) else {}
    found = []
    for group in data.get("files") if isinstance(data.get("files"), list) else []:
        checks = group.get("checks") if isinstance(group, dict) else None
        for check in (c for c in (checks if isinstance(checks, list) else []) if isinstance(c, dict)):
            candidates = check.get("candidates") if isinstance(check.get("candidates"), list) else []
            found += [{"name": check.get("name"), "file": at.get("file"), "line": at.get("line")}
                      for at in ({"file": group.get("file"), "line": check.get("line")}, *candidates)
                      if isinstance(at, dict)]
    return found


def load_plan_not_compared(path: str) -> set[str]:
    """The names plan gave no check (#1061), from its `notCompared`: none
    when the key is absent or no list, and an item that is no string is
    left out."""
    data = _read_json(path, "--plan")
    names = data.get("notCompared") if isinstance(data, dict) else None
    return {name for name in names if isinstance(name, str)} if isinstance(names, list) else set()


def load_plan_cited_files(path: str) -> dict[str, list[str]]:
    """{name: the files the skill cites for it} from plan's `citedFiles`:
    none when the key is absent (an older plan) or no map."""
    data = _read_json(path, "--plan")
    cited = data.get("citedFiles") if isinstance(data, dict) else None
    return {name: [f for f in files if isinstance(f, str)] for name, files in cited.items()
            if isinstance(files, list)} if isinstance(cited, dict) else {}


def load_plan_doc_places(path: str) -> dict[str, set[tuple[str, int]]]:
    """{name: each place (parse_at's (path, line)) an `imports` or `members`
    item of its check gives} from a Deep-tier plan's checks (#1084): the
    places a judge's `doc_errors` item of the name may be at. A plan
    without --doc-errors gives none, and an item whose `at` does not parse
    is left out."""
    data = _read_json(path, "--plan")
    groups = data.get("files") if isinstance(data, dict) else None
    places: dict[str, set[tuple[str, int]]] = {}
    for group in groups if isinstance(groups, list) else []:
        checks = group.get("checks") if isinstance(group, dict) else None
        for check in checks if isinstance(checks, list) else []:
            if not (isinstance(check, dict) and isinstance(check.get("name"), str)):
                continue
            for key in ("imports", "members"):
                items = check.get(key)
                for item in items if isinstance(items, list) else []:
                    place = _inventory().parse_at(item.get("at")) if isinstance(item, dict) else None
                    if place is not None:
                        places.setdefault(check["name"], set()).add(place)
    return places


def plan_left_out(path: str, responses: list[tuple[str, list[dict] | None]]) -> list[str]:
    """One breach for each file a batch of plan's output (its `batches[]`) gave its judge that no object of that
    batch's own response names (#1188), however either writes its path: a judge whose response left out a file it
    was given would score that file's checks as matching. `responses` are the --results files in the order given,
    each with its objects (None for one that breaks the schema, whose breaches stand alone): the nth is batch n's
    response, n from 1 as coverage-check §2 numbers `signatures-<n>.txt`, so another batch's response never names
    a file for it. A breach names the batch as `batches[<n>]`, the path given at its position and the file; a
    batch with no --results file at its position leaves out each of its files, and a --results file past the last
    batch is one breach naming it. The entry "" is named by an object that names its first check's first `bound`
    file, the `file` its judge gives (none to give, nothing to check); a plan whose `batches[]` is empty (the
    fallback scan's) checks nothing."""
    data = _read_json(path, "--plan")
    planned = data.get("batches") if isinstance(data, dict) else None
    if not (isinstance(planned, list) and all(
            isinstance(batch, dict) and isinstance(batch.get("files"), list)
            and all(isinstance(file, str) for file in batch["files"]) for batch in planned)):
        raise InputError(f"--plan {path} is not score-signatures.py plan output (no `batches` list of file lists)")
    groups = data.get("files")
    by_file: dict[str, list] = {}
    for group in groups if isinstance(groups, list) else []:
        if isinstance(group, dict):
            checks = group.get("checks")
            by_file.setdefault(str(group.get("file") or ""), checks if isinstance(checks, list) else [])
    breaches = []
    for n, batch in enumerate(planned, 1):
        given_path, objects = responses[n - 1] if n <= len(responses) else (None, [])
        if objects is None:
            continue
        named = {_path(result["file"]) for result in objects}
        where = given_path if given_path is not None else f"no --results file at position {n}"
        for file in batch["files"]:
            given, how = file, ""
            if file == "":
                checks = by_file.get(file) or []
                first = checks[0] if checks and isinstance(checks[0], dict) else {}
                bound = first.get("bound") if isinstance(first.get("bound"), list) else []
                given = _record_file(bound[0]) if bound and isinstance(bound[0], dict) else ""
                how = ' (the files[] entry "", by its first check\'s first `bound` file)'
            if given and _path(given) not in named:
                breaches.append(f"batches[{n}] ({where}): no result object names `{given}`{how}, "
                                f"a file the batch gave its judge")
    if planned:
        breaches += [f"{extra}: --results file {k} has no batch (the plan lists {len(planned)}): pass one --results "
                     f"per batch, in batch order"
                     for k, (extra, _) in enumerate(responses[len(planned):], len(planned) + 1)]
    return breaches


def check_result(item: object, where: str) -> list[str]:
    """The schema breaches of one per-file result object."""
    if not isinstance(item, dict):
        return [f"{where} is not a JSON object"]
    errors = []
    if not (isinstance(item.get("file"), str) and item["file"].strip()):
        errors.append(f"{where}: `file` must be a non-empty string")
    for key in ("exports_found", "types_found"):
        value = item.get(key)
        if value is not None and not (isinstance(value, list) and all(isinstance(v, str) for v in value)):
            errors.append(f"{where}: `{key}` must be a list of strings when present")
    mismatches = item.get("signature_mismatches")
    if not isinstance(mismatches, list):
        errors.append(f"{where}: `signature_mismatches` must be present and a list (may be empty)")
        return errors
    for i, entry in enumerate(mismatches):
        at = f"{where}.signature_mismatches[{i}]"
        if not isinstance(entry, dict):
            errors.append(f"{at} is not an object")
            continue
        missing = [f for f in MISMATCH_FIELDS if f not in entry]
        if missing:
            errors.append(f"{at} missing field(s): {', '.join(missing)}")
            continue
        line = entry["line"]
        if isinstance(line, bool) or not isinstance(line, int) or line < 1:
            errors.append(f"{at}: `line` must be a line number (an integer from 1)")
        for field in ("name", "source_sig", "documented_sig", "issue"):
            if not (isinstance(entry[field], str) and entry[field].strip()):
                errors.append(f"{at}: `{field}` must be a non-empty string")
        if entry.get("difference") is not None and entry["difference"] not in DIFFERENCES:
            errors.append(f"{at}: `difference` must be one of {', '.join(DIFFERENCES)} when present, "
                          f"not {json.dumps(entry['difference'])}")
        # The body line that returns the documented type: the fact an annotation-contradicted mismatch rests on.
        evidence = entry.get("evidence_line")
        if entry.get("difference") == CONTRADICTED:
            if isinstance(evidence, bool) or not isinstance(evidence, int) or evidence < 1:
                errors.append(f"{at}: `evidence_line` must be a line number (an integer from 1) with `difference` "
                              f"{CONTRADICTED}, not {json.dumps(evidence)}")
        elif evidence is not None:
            errors.append(f"{at}: `evidence_line` is given only with `difference` {CONTRADICTED}, "
                          f"not {json.dumps(entry.get('difference'))}")
        # The candidate a mismatch was found at, when the plan handed the judge several.
        if entry.get("file") is not None and not (isinstance(entry["file"], str) and entry["file"].strip()):
            errors.append(f"{at}: `file` must be a non-empty string when present, not {json.dumps(entry['file'])}")
        # The documented form a mismatch is reported for, when the check offered `alternatives`.
        form = entry.get("form")
        if form is not None and (isinstance(form, bool) or not isinstance(form, int) or form < 0):
            errors.append(f"{at}: `form` must be an index (an integer from 0) when present, not {json.dumps(form)}")
    return errors


def parse_result_text(text: str, where: str) -> tuple[list[dict], list[str]]:
    """(the result objects, the schema breaches) of one subagent response."""
    inner = _inventory().strip_fences(text)
    try:
        data = json.loads(inner)
    except json.JSONDecodeError as exc:
        return [], [f"{where} is not valid JSON: {exc.msg}"]
    items = data if isinstance(data, list) else [data]
    errors = []
    for i, item in enumerate(items):
        errors += check_result(item, where if len(items) == 1 else f"{where}[{i}]")
    return ([] if errors else items), errors


def load_results(paths: list[str]) -> tuple[list[dict], list[str], list[tuple[str, list[dict] | None]]]:
    """Every result object of the --results files, every schema breach, and each file apart (#1188): its path as
    given, with its own objects, or None when it breaks the schema, so plan_left_out holds each batch's response
    to that batch alone."""
    results, violations, responses = [], [], []
    for path in paths:
        items, errors = parse_result_text(_read_text(path, "--results"), Path(path).name)
        results += items
        violations += errors
        responses.append((path, None if errors else items))
    return results, violations, responses


def _found_unrecorded(results: list[dict],
                      bound: dict[str, dict[int, dict]]) -> tuple[dict[str, set[tuple[str, int]]], list[str]]:
    """({each name a judge found an unrecorded declaration of: the file and
    line of each}, the notes on each item it drops): each result's `unrecorded` items, {"name", "file",
    "line"}, the place in a body a form of `name` is bound to (`bound`,
    read from --plan) where the judge found the name's declaration. An
    item that is no object, leaves `name` or `file` blank, gives no line
    number, or names a file no form of its name is bound to an unrecorded
    declaration in is dropped with a note, never a schema breach: it only
    keeps its name compared."""
    found, notes = {}, []
    for result in results:
        items = result.get("unrecorded")
        if items is None:
            continue
        for i, item in enumerate(items if isinstance(items, list) else [items]):
            where = f"the result for `{result.get('file')}`: unrecorded[{i}]"
            name = item.get("name") if isinstance(item, dict) else None
            file = item.get("file") if isinstance(item, dict) else None
            if not (isinstance(name, str) and name.strip() and isinstance(file, str) and file.strip()
                    and _is_line(item.get("line"))):
                notes.append(f"{where} is no {{\"name\", \"file\", \"line\"}} object with a line number: dropped")
            elif not any(at.get("unrecorded") and _path(at["file"]) == _path(file)
                         for at in bound.get(name, {}).values()):
                notes.append(f"{where} names `{file}`, where no form of `{name}` is bound to an unrecorded "
                             "declaration: dropped")
            else:
                found.setdefault(name, set()).add((_path(file), item["line"]))
    return found, notes


# --------------------------------------------------------------------------
# Plan and score
# --------------------------------------------------------------------------


def _has_signature(entry: dict) -> bool:
    """`params`, `return_type` or `usage_signature` as a list or a non-blank
    string, or, for a kind the inventory contract gives `params`
    (validate-inventory.py's SIGNATURE_KINDS), an empty `params` string: the
    form of one that takes none. A `command` (a command-line command) and a
    `tool` (a tool a server exposes to an agent) have none: no source
    declaration is their form (validate-inventory.py's INTERFACE_KINDS)."""
    if entry.get("kind") in _inventory().INTERFACE_KINDS:
        return False
    if entry.get("kind") in _inventory().SIGNATURE_KINDS and isinstance(entry.get("params"), str):
        return True
    return any(
        isinstance(entry.get(f), list) or (isinstance(entry.get(f), str) and entry[f].strip())
        for f in _inventory().SIGNATURE_FIELDS
    )


def _partial(fields: dict) -> bool:
    return fields.get("signature_form") == "partial"


def _lists_params(fields: dict) -> bool:
    params = fields.get("params")
    return (isinstance(params, str) and bool(params.strip())) or (isinstance(params, list) and bool(params))


def _claims_none(fields: dict) -> bool:
    """A blank `params` (`""` or `[]`): the form claims the export takes none (#1025), where one with no `params`
    (absent or null) claims nothing about parameters."""
    return isinstance(fields.get("params"), (str, list)) and not _lists_params(fields)


def _gives_usage(fields: dict) -> bool:
    """A non-blank `usage_signature` string, or a list holding one."""
    usage = fields.get("usage_signature")
    return any(isinstance(u, str) and bool(u.strip()) for u in (usage if isinstance(usage, list) else [usage]))


def _lists_members(fields: dict) -> bool:
    """A non-blank `params` string or non-empty list, or a non-blank
    `usage_signature` string or a list holding one: an entry that says what
    the name takes (a component's usage form names its props even when its
    `params` is empty)."""
    return _lists_params(fields) or _gives_usage(fields)


def _gives_return(fields: dict) -> bool:
    """A `return_type` that states a return type (_states_return, in every
    language's reading: a list of value names such as `(nodes, edges)`, and
    a blank one, state none): an entry that says what the name gives back,
    even when it lists no member (#914)."""
    return _states_return(_field_text(fields.get("return_type")))


def _rank(fields: dict) -> tuple[bool, bool, bool]:
    """How one of several entries of a name ranks, lowest compared first."""
    return not _lists_members(fields), _partial(fields), not _lists_params(fields)


def _form(entry: dict) -> dict:
    """The documented signature fields of one inventory entry, with its `signature_form` when it has one."""
    fields = {f: entry[f] for f in _inventory().SIGNATURE_FIELDS if f in entry}
    if entry.get("signature_form") is not None:
        fields["signature_form"] = entry["signature_form"]
    return fields


def _field_text(value: object) -> str:
    """A signature field as one text (validate-inventory.py's field_text, which the floor check reads too): a
    list's items joined with `, `, whitespace runs as one space, "" for null."""
    return _inventory().field_text(value)


def _form_key(fields: dict) -> tuple:
    """What a form says, for telling two entries apart (validate-inventory.py's form_key, which the floor check
    reads too): a null, blank or empty key read as absent, and the `signature_form` label left out
    (documented_forms keeps the full one)."""
    return _inventory().form_key(fields)


def _strictness(fields: dict) -> tuple[bool, bool]:
    """How strict one of two entries that say the same thing (_form_key) is, the stricter standing for both: a
    blank `params` claims the export takes none (#1025), which one with no `params` never claims, so it comes
    first, whatever either's label, and then a full form before a partial one."""
    return _claims_none(fields), not _partial(fields)


def _entry_key(entry: dict) -> str | None:
    """The name an inventory entry's form is planned, counted and graded under: its `name`, a non-empty string;
    for a `method`, `{owner}.{name}` when its `owner` is a non-empty string (#1088), so it never merges with a
    function of its bare name, and None when it gives no owner (never compared)."""
    name, owner = entry.get("name"), entry.get("owner")
    if not (isinstance(name, str) and name):
        return None
    if entry.get("kind") != "method":
        return name
    return f"{owner}.{name}" if isinstance(owner, str) and owner else None


def method_keys(inventory: list[dict]) -> dict[str, tuple[str, str]]:
    """{`{owner}.{name}`: (its owner, its bare name)} for each `method`
    entry with a signature (_has_signature) that gives an `owner` (#1088):
    plan checks it at its owner's surface record, its bare name the member
    the judge compares it with, and score counts it in Signature Accuracy
    when the plan holds that check."""
    return {key: (entry["owner"], entry["name"]) for entry in inventory
            if entry.get("kind") == "method" and (key := _entry_key(entry)) is not None and _has_signature(entry)}


def _forms_and_places(inventory: list[dict]) -> dict[str, list[tuple[dict, list[tuple[str, int]]]]]:
    """{name: [(each of documented_forms' forms, the places the entries
    that give it write it, from their `at`: (its path, its line))]}, in
    documented_forms' order, a `method` that gives an `owner` under
    `{owner}.{name}` (_entry_key). An entry with no good `at` adds no place."""
    entries: dict[str, list[tuple[dict, list[tuple[str, int]]]]] = {}
    for entry in inventory:
        name = _entry_key(entry)
        if name is None or not _has_signature(entry):
            continue
        forms, fields = entries.setdefault(name, []), _form(entry)
        place = _inventory().parse_at(entry.get("at"))
        places = [place] if place is not None else []
        same = next((i for i, (f, _) in enumerate(forms) if _form_key(f) == _form_key(fields)), None)
        if same is None:
            forms.append((fields, places))
        elif _strictness(fields) > _strictness(forms[same][0]):
            # the stricter entry, in the inventory order it has, as the rank would have ordered it
            places = forms[same][1] + places
            del forms[same]
            forms.append((fields, places))
        else:
            forms[same][1].extend(places)
    out: dict[str, list[tuple[dict, list[tuple[str, int]]]]] = {}
    for name, forms in entries.items():
        # stable: of forms that rank alike, inventory order
        first, *others = sorted(forms, key=lambda form: _rank(form[0]))
        out[name] = [first, *(f for f in others if _lists_members(f[0]) or _gives_return(f[0]))]
    return out


def _shared_places(inventory: list[dict]) -> dict[str, set[tuple[str, int]]]:
    """{name: each place (parse_at's (path, line)) where the inventory's
    entries give the name two or more forms that differ (_form_key), such as a
    table row that documents one declaration's form and quotes another's as a
    contrast}. For a name declared more than once, the citations of such a
    place bind none of its forms (#918): they cannot say which form they are
    for (_bindings). Entries that say the same thing
    at one place are one form, so their place is not shared; a `method`
    writes a form of `{owner}.{name}` (_entry_key), never of its bare name,
    and an entry with no form writes none."""
    keys: dict[tuple[str, tuple[str, int]], set[tuple]] = {}
    for entry in inventory:
        name, place = _entry_key(entry), _inventory().parse_at(entry.get("at"))
        if name is None or place is None or not _has_signature(entry):
            continue
        keys.setdefault((name, place), set()).add(_form_key(_form(entry)))
    shared: dict[str, set[tuple[str, int]]] = {}
    for (name, place), forms in keys.items():
        if len(forms) > 1:
            shared.setdefault(name, set()).add(place)
    return shared


def _places_by_name(inventory: list[dict]) -> dict[str, set[tuple[str, int]]]:
    """{name: every place the inventory gives it, (its path, its line) from
    an entry's good `at`}, a form plan drops (one that lists no member and
    states no return type, after another) and an entry with no form
    included; a `method` is a place of `{owner}.{name}` (_entry_key), never
    of its bare name."""
    spots: dict[str, set[tuple[str, int]]] = {}
    for entry in inventory:
        name, place = _entry_key(entry), _inventory().parse_at(entry.get("at"))
        if name is not None and place is not None:
            spots.setdefault(name, set()).add(place)
    return spots


def documented_forms(inventory: list[dict]) -> dict[str, list[dict]]:
    """{name: [its documented signature, *its alternatives]} for each
    documented export with a signature, a `method` that gives an `owner`
    under `{owner}.{name}` (_entry_key): its distinct forms (_form), ranked.
    Of several entries of one name, one that lists parameters or gives a
    usage form (_lists_members) is compared before one that does neither
    (empty or no `params` and no usage form: it never hides one that says
    what the name takes), then a full one (no `signature_form`, or `full`)
    before a partial one (a form the skill also gives in full is held to
    it), then, of two full or two partial forms, one that lists parameters
    is compared before one that gives only a usage form, else the first.
    The first is the documented signature; the others that list members or
    state a return type (_gives_return) follow it, in that order, as the
    alternatives the judge compares too (a skill that documents a name
    briefly in one place and in full in another, or a call example beside a
    form that states only what it returns, #914): one that lists no member
    ranks after every one that does, so it never changes the documented
    signature. A form that lists no member and states no return type is
    never an alternative. Two entries that say the same thing (_form_key)
    are one form, and the stricter stands (_strictness): of a blank `params`
    against none, the blank one, which claims the export takes none (#1025),
    whatever either's label, and of two that differ only by the partial
    label, the full one, so the grade never rests on which entry comes
    first."""
    return {name: [fields for fields, _ in forms] for name, forms in _forms_and_places(inventory).items()}


def documented_signatures(inventory: list[dict]) -> dict[str, dict]:
    """{name: its documented signature fields}: the first of its
    documented_forms, the one a check holds as `documented`."""
    return {name: forms[0] for name, forms in documented_forms(inventory).items()}


def documented_names(inventory: list[dict]) -> set[str]:
    return {e["name"] for e in inventory
            if isinstance(e.get("name"), str) and e["name"] and e.get("kind") != "method"}


def _record_file(record: dict) -> str:
    """A surface record's file, "" for none or a blank one."""
    file = str(record.get("file") or "")
    return file if file.strip() else ""


def _records_by_name(exports: list[dict]) -> dict[str, list[dict]]:
    """{name: its surface records}, by file then line: a record with no file
    last and, in one file, a record with a line before one with none, so a
    by-eye record stands in neither for the file an extraction names nor for
    the line it records there (#921; a file the two write differently, such
    as `./src/a.py` and `src/a.py`, is _lined_records's to settle)."""
    by_name: dict[str, list[dict]] = {}
    for record in sorted(exports, key=lambda r: (not _record_file(r), _record_file(r), not _is_line(r.get("line")),
                                                 r.get("line") if _is_line(r.get("line")) else 0)):
        name = record.get("name")
        if isinstance(name, str) and name:
            by_name.setdefault(name, []).append(record)
    return by_name


def _lined_records(records: list[dict]) -> list[dict]:
    """`records` (a name's surface records, never its `otherDeclarations`)
    less each one with a file and no line whose file, as _path reads both,
    holds another of them with a line (#921): after a `readByEye` rerun of
    `surface`, the extraction's record and a by-eye one with no line share
    a file, and the extraction's line wins there. A record with no file is
    kept (it sorts last), and so is a line-less record of a file none of
    `records` gives a line, which still stands in for that file."""
    lined = {_path(_record_file(r)) for r in records if _record_file(r) and _is_line(r.get("line"))}
    return [r for r in records
            if not _record_file(r) or _is_line(r.get("line")) or _path(_record_file(r)) not in lined]


def signature_universe(names: list[str], exports: list[dict], internal: list[dict] | None = None) -> set[str]:
    """The names whose documented signature is compared: the `all` set
    (`names`) plus every name on the surface's export records and on its
    `internalDeclarations` (`internal`). A nested Python top's names leave
    `all` but keep their records, so a documented one still has its
    signature checked, and so does a documented extra, a name no entry
    point exports that the extraction declares in a scoped-in file."""
    return set(names) | set(_records_by_name(exports)) | set(_records_by_name(internal or []))


def _records_or_internal(exports: list[dict], internal: list[dict] | None) -> dict[str, list[dict]]:
    """{name: its surface records, else its `internalDeclarations` entries
    (`internal`)}, each in _records_by_name's order. A name with a record
    keeps its records alone: its other declarations are its
    `otherDeclarations`."""
    return {**_records_by_name(internal or []), **_records_by_name(exports)}


def _less_listed(names: list[str] | None, exports: list[dict], internal: list[dict] | None) -> tuple:
    """`names` and `exports` less a `default` that only a .js file's export list names (origin `listed-default`), which
    gives no certain declaration to compare with, and the names that leaves with nothing to compare."""
    kept = [e for e in exports if e.get("origin") != "listed-default"]
    listed = set(_records_by_name(exports)) - set(_records_by_name(kept))
    return names and [n for n in names if n not in listed], kept, listed - set(_records_by_name(internal or []))


def _path(file: str) -> str:
    """A path as a citation, a candidate and a surface record compare (validate-inventory.py's _cited_path)."""
    return _inventory()._cited_path(file)


def _candidate(record: dict) -> dict:
    """A surface record or an other declaration as a check names it: its file, line and signature line."""
    return {"file": _record_file(record), "line": record.get("line"), "signatureLine": record.get("signatureLine")}


def _check_at(name: str, records: list[dict], skill_dir: str | None,
              texts: list[list[str]] | None) -> tuple[dict, list[dict] | None]:
    """(the surface record the check of `name` is planned at, the candidates
    the judge reads, or None), of `records` less a line-less one of a file
    another of them gives a line (_lined_records, before the first record is
    picked: a `./` spelling of the file sorts first). One file among them:
    the first record. Several: the record whose file the skill cites on a
    line that names `name` when exactly one of them is cited (the first
    such record), else the first record, with every record that names a
    file as a candidate. `texts` is the skill's Markdown, read once
    (skill_markdown_lines)."""
    records = _lined_records(records)
    first = records[0] if records else {}
    filed = [r for r in records if _record_file(r)]
    if len(filed) < 2 or len({_path(_record_file(r)) for r in filed}) < 2:
        return first, None
    if skill_dir is not None:
        cited = {_path(_record_file(r)) for r in filed} & _inventory()._skill_cited_files(Path(skill_dir), name, texts)
        if len(cited) == 1:
            return next(r for r in filed if _path(_record_file(r)) in cited), None
    return first, [_candidate(r) for r in filed]


def _declaration_file_stem(file: str) -> str | None:
    """A TypeScript declaration file's path (as _path reads it) less its
    `.d.ts`, `.d.mts` or `.d.cts` (`src/index` for `src/index.d.ts`), any
    letter case; None for any other file."""
    path = _path(file)
    for ending in TYPE_DECLARATION_ENDINGS:
        if path.lower().endswith(ending):
            return path[: -len(ending)]
    return None


def _javascript_stem(file: str) -> str | None:
    """A JavaScript file's path (as _path reads it) less its extension
    (`src/index` for `src/index.js`); None for any other file, a declaration
    file included."""
    if not file or _extension(file) not in JS_EXTENSIONS or _declaration_file_stem(file) is not None:
        return None
    path = _path(file)
    return path[: -len(_extension(file))]


def _beside(record: dict, declarations: list[dict]) -> list[dict]:
    """Of `declarations`, those in the declaration file beside the
    JavaScript declaration `record` (the same path less its extension:
    `src/index.d.ts` for `src/index.js`), which types it; [] for a record in
    any other file."""
    stem = _javascript_stem(_record_file(record))
    if stem is None:
        return []
    return [d for d in declarations if _record_file(d) and _declaration_file_stem(_record_file(d)) == stem]


def _uncompared(record: dict, declarations: list[dict]) -> bool:
    """A JavaScript declaration whose own line writes no parameters to compare: a class that extends another, whose
    constructor can be the base's, or a const bound to another value (`export const uid = other.uid;`). A candidate
    keeps no kind: it is read from the declaration at its file and line."""
    at = (_path(_record_file(record) or ""), record.get("line"))
    own = next((d for d in declarations if (_path(_record_file(d) or ""), d.get("line")) == at), record)
    line = own.get("signatureLine")
    if not isinstance(line, str):
        return False
    if own.get("kind") == "class":
        return " extends " in line
    return own.get("kind") in ("const", "variable") and "(" not in line and "=>" not in line


def _typed_declarations(record: dict, records: list[dict], others: list[dict],
                        cited: frozenset[str] | set[str] | None = frozenset()) -> list[dict]:
    """The declarations that type a JavaScript declaration of a name, the
    check's `record` or a candidate in a `.js`, `.jsx`, `.mjs` or `.cjs`
    file (JS_EXTENSIONS), of the name's surface `records` and its `others`
    (its `otherDeclarations`): those in the TypeScript declaration file
    (TYPE_DECLARATION_ENDINGS) beside it (_beside) when there is one. Else
    those in another declaration file, less one beside another JavaScript
    declaration of the name or sharing its basename (`lib/utils.d.ts` types
    `lib/utils.js`, `types/server.d.ts` types `lib/server.js`), as it would
    type a different function of the name, and less an other declaration in
    a file classify-stale's lookup never reads (a folder the source walk
    skips, such as a vendored, example, fixture, build output or test
    folder, or a test file: skf-verify-provenance-completeness.py
    lookup_skips_declaration), never one of the package's exports the
    surface records (its types entry in `dist/` or `esm/`, say); of those
    left, the ones with the record's basename
    (`types/client.d.ts` for `lib/client.js`) when there are any, else each
    one, such as a root `index.d.ts` that types `src/index.js`. After any of
    these comes each one left out for its place alone whose file the skill
    cites for the name: its provenance map (the surface's `cited` mark) or a
    form of the name (`cited`, the files their own citations give; None for
    a method's check, which takes none of these: its JavaScript class can
    bind the member at run time, so the file could only add a gap), never
    for a declaration whose own line writes no parameters (_uncompared),
    which counts as matching by the rules: there too the file could only add
    a gap. A declaration file states the types and the optionality a caller is
    checked against, which an untyped JavaScript parameter list leaves out
    (`uid(length?: number): string` for `uid(len)`), so plan offers each as
    a candidate beside the JavaScript declaration. [] for a record in any
    other file."""
    stem = _javascript_stem(_record_file(record))
    if stem is None:
        return []
    declarations = [*records, *others]
    beside = _beside(record, declarations)
    base = stem.rsplit("/", 1)[-1]
    typing_others = {s for s in (_javascript_stem(_record_file(d)) for d in declarations)
                     if s is not None and s != stem}
    taken = {s.rsplit("/", 1)[-1] for s in typing_others} - {base}
    lookup = _lookup()
    typed, cited_there = [], []
    cited = None if cited is not None and _uncompared(record, declarations) else cited
    for d in declarations:
        file = _record_file(d)
        typing = _declaration_file_stem(file) if file else None
        if typing is None or typing in typing_others or typing.rsplit("/", 1)[-1] in taken:
            continue
        name, path = d.get("name") or "", _path(file)
        if not (any(d is o for o in others) and lookup.lookup_skips_declaration(name, path, [], [])):
            typed.append(d)
        elif cited is not None and (d.get("cited") is True or path in cited):
            cited_there.append(d)
    same = [d for d in typed if _declaration_file_stem(_record_file(d)).rsplit("/", 1)[-1] == base]
    return (beside or same or typed) + cited_there


def _with_typed_candidates(record: dict, candidates: list[dict] | None, records: list[dict], others: list[dict],
                           cited: frozenset[str] | set[str] | None = frozenset()) -> list[dict] | None:
    """`candidates` (_check_at's, or None) with each declaration of the
    name's surface `records` and its `others` that types one of them
    (_typed_declarations, `cited` the files the name's forms cite), the
    record itself when there were none, added once per file and line: the
    record first when there were none, so the judge reads both and a form
    matching either is no mismatch."""
    offered = list(candidates) if candidates else [_candidate(record)]
    typed = [d for c in offered for d in _typed_declarations(c, records, others, cited)]
    if not typed:
        return candidates
    seen = {(_path(c["file"]), c.get("line")) for c in offered if c.get("file")}
    for declaration in typed:
        key = (_path(_record_file(declaration)), declaration.get("line"))
        if key not in seen:
            seen.add(key)
            offered.append(_candidate(declaration))
    return offered


def _form_cited_files(name: str, places: list[list[tuple[str, int]]], every: set[tuple[str, int]],
                      texts: dict[str, list[str]]) -> set[str]:
    """The files the own citations of the forms of `name` (form n written at
    `places[n]`) name, read in the skill's `texts` beside `every` place of
    the name, as _bindings reads them."""
    return {file for at in places for path, line in at for file, _, _ in _inventory().form_citations(
        texts.get(path) or [], line, name, {other for where, other in every if where == path and other != line})}


def _span_end(located: list[dict], file: str, line: object) -> int | None:
    """The last line of the declaration at `file` and `line`, for a citation
    of its body: the line before the next declaration `located` (the
    surface's records, its `otherDeclarations` and its
    `internalDeclarations`, of every name) records in that file, or
    sys.maxsize when none follows it (it runs to the end of the file). The
    extraction records no declaration's last line, so the next
    declaration it records bounds it, as it bounds an annotation-contradicted
    `evidence_line` in score. None for a declaration with no line."""
    if not _is_line(line):
        return None
    following = _next_declaration(located, file, line)
    return sys.maxsize if following is None else max(line, following - 1)


def _typing_pairs(declarations: list[dict]) -> dict[tuple[str, object], list[dict]]:
    """{(file, line) of each declaration of a pair: the pair}: a JavaScript
    declaration of `declarations` (the name's, each once per file and line)
    that no other JavaScript declaration of them shares its path less its
    extension with (one line, one file: `src/index.js` beside no
    `src/index.mjs`), with the declarations of the declaration file beside
    it that types it (_beside) after it. A form whose own citations name
    the JavaScript declaration of a pair is bound to the pair (_bindings,
    #1354)."""
    pairs: dict[tuple[str, object], list[dict]] = {}
    stems = [_javascript_stem(_record_file(d)) for d in declarations]
    for declaration, stem in zip(declarations, stems):
        typed = _beside(declaration, declarations) if stem is not None and stems.count(stem) == 1 else []
        if typed:
            pair = [declaration, *typed]
            for member in pair:
                pairs[(_path(_record_file(member)), member.get("line"))] = pair
    return pairs


def _bindings(name: str, records: list[dict], others: list[dict], places: list[list[tuple[str, int]]],
              every: set[tuple[str, int]], texts: dict[str, list[str]], shared: set[tuple[str, int]],
              located: list[dict], unrecorded: bool = False,
              documented_at: dict[tuple[str, int], set[str]] | None = None) -> list[dict]:
    """The forms of `name` bound to a declaration (#918): {"form": its index
    (0 `documented`, n the nth alternative), "file", "line",
    "signatureLine"} for each form whose own citations name exactly one of
    the name's declarations, its surface `records` with a file (less a
    line-less one of a file another of them gives a line, _lined_records)
    and its `others` (the surface's `otherDeclarations`), each once per file
    and line. A form's own citations are those of the places its entries write
    it (`places`, from their `at`), in the skill's Markdown `texts` by path,
    as validate-inventory.py's form_citations reads them, with the name's
    other places in that file (of `every` place the inventory gives it,
    _places_by_name) as those a fenced block's own citations must not be
    shared with; a place in `shared` (_shared_places: one that writes two
    forms of the name that differ) gives none when the name is declared more
    than once (in two files, or at two lines of one), so a form written only
    there is compared as one with no own citation. A name declared once
    keeps them: they can bind a form to no other declaration, and give the
    judge the line of the one there is. One names a declaration as
    cites_declaration says: its file, with no line, or at a line or in a
    range that holds a line of its span, from its line to the line before
    the next declaration `located` records in that file (_span_end). A form
    whose citations name none, or two, is bound to nothing, except that a
    form whose citations name a JavaScript declaration, alone or with the
    declaration file beside it that types it (_typing_pairs, #1354), is
    bound to the JavaScript one with the pair as its `candidates`, so the
    judge compares it with both, as a bound overload set is the whole set;
    one whose citations name that declaration file alone is bound to it
    alone, its types checked against the file it cites. Another
    form whose citations name none is bound to nothing, except, with
    `unrecorded` (a name that is no method's `{owner}.{name}`) for a name
    with other than one surface record that names a file (none, or two or
    more, so the form could mean none of them; its `others` are never a
    check's location, and a candidate only as a declaration file that types
    a JavaScript record, so they do not count), a form whose
    citations name none and cite, inside the span of one declaration of a
    name no entry documents at the form's own places (`documented_at`: the
    names each place of the inventory documents), one file that holds none
    of the name's declarations: a declaration the extraction does not
    record, such as a function nested in another (the recipes record
    top-level declarations alone). That form is bound to the declaration
    whose span it cites as an unrecorded declaration (_unrecorded_place),
    so it is never compared with a same-named declaration in a file it
    does not cite while that body declares the name. A name with one such
    record keeps it: a form that cites a call or a re-export of it in
    another file means that declaration."""
    inventory = _inventory()
    declarations, seen = [], set()
    for declaration in [r for r in _lined_records(records) if _record_file(r)] + others:
        key = (_path(_record_file(declaration)), declaration.get("line"))
        if key not in seen:
            seen.add(key)
            declarations.append(declaration)
    declared = {_path(_record_file(d)) for d in declarations}
    documented_at = documented_at or {}
    # The check's location and candidates come from the surface records alone: an other declaration never counts.
    recorded = {(_path(_record_file(r)), r.get("line")) for r in _lined_records(records) if _record_file(r)}
    ends = [_span_end(located, _record_file(d), d.get("line")) for d in declarations]
    # A JavaScript declaration and the declaration file beside it that types it (#1354).
    pairs = _typing_pairs(declarations)
    # declared once (one file, at most one line in it, a per-file record with no line beside it, one kept only when
    # no surface record there has a line): no other declaration a shared place's citation could bind a form to, so
    # its shared places still bind
    homonyms = (len({_path(_record_file(d)) for d in declarations}) > 1
                or sum(_is_line(d.get("line")) for d in declarations) > 1)
    bound = []
    for index, at in enumerate(places):
        citations = set()
        for path, line in at:
            if homonyms and (path, line) in shared:
                continue
            others_there = {other for where, other in every if where == path and other != line}
            citations |= inventory.form_citations(texts.get(path) or [], line, name, others_there)
        named = [d for d, end in zip(declarations, ends)
                 if inventory.cites_declaration(citations, _record_file(d), d.get("line"), end)]
        pair = pairs.get((_path(_record_file(named[0])), named[0].get("line"))) if named else None
        # citations of the JavaScript declaration of a pair, alone or with its declaration file: bound to both; of
        # the declaration file alone: bound to it alone, so its types are checked against the file cited
        typed = (pair is not None and any(d is pair[0] for d in named)
                 and all(any(d is m for m in pair) for d in named))
        if len(named) == 1 or typed:
            item = {"form": index, **_candidate(pair[0] if typed else named[0])}
            if typed:
                item["candidates"] = [_candidate(m) for m in pair]
            bound.append(item)
        elif unrecorded and not named and len(recorded) != 1:
            here = set().union(*(documented_at.get(place, set()) for place in at))
            place = _unrecorded_place(citations, declared, located, here)
            if place is not None:
                bound.append({"form": index, **place})
    return bound


def _offer_captioned(check: dict, file: str, places: list[list[tuple[str, int]]], declarations: list[dict],
                     texts: dict[str, list[str]], located: list[dict], name: str, owner: str | None) -> None:
    """Each form of `check` (form n written at `places[n]`) offered, beside
    everything the check compares it with, each of the name's
    `declarations` (surface records and other declarations) that a caption
    of the form cites (validate-inventory.py's form_captions, with the
    `name` and, for a method, its `owner`), as `candidates` of its `bound`
    item (#1315). A caption never narrows what a form is compared with, so
    one read wrongly fails no form that matches without it. A form bound to
    nothing gets an item at the check's location in `file`, its
    `candidates` the check's or that location, then the ones added, each
    marked `caption`, so score names one of the others on a tie. One in a
    check with no file, compared with nothing, gets none, and neither does
    a form bound to an unrecorded declaration: what it is compared with
    depends on whether the body it cites declares the name."""
    bound = {item["form"]: item for item in check.get("bound") or []}
    offered = check.get("candidates") or [_candidate({**check, "file": file})]
    for form, at in enumerate(places):
        item = bound.get(form)
        if (not file) if item is None else item.get("unrecorded"):
            continue
        compared = offered if item is None else item.get("candidates") or [_candidate(item)]
        seen = {(_path(_record_file(c)), c.get("line")) for c in compared}
        left = [d for d in declarations if (_path(_record_file(d)), d.get("line")) not in seen]
        if not left:
            continue
        cited = set().union(*(_inventory().form_captions(texts.get(path) or [], line, name, owner)
                              for path, line in at))
        added = {(_path(_record_file(d)), d.get("line")): {**_candidate(d), "caption": True}
                 for d in left if _inventory().cites_declaration(
                     cited, _record_file(d), d.get("line"), _span_end(located, _record_file(d), d.get("line")))}
        if added:
            item = item or {"form": form, **offered[0]}
            bound[form] = {**item, "candidates": [*compared, *added.values()]}
    if bound:
        check["bound"] = [bound[form] for form in sorted(bound)]


def _enclosing(located: list[dict], file: str, first: int, last: int) -> list[dict] | None:
    """The declarations `located` records in `file` at the line of the one whose span (from its line to the next
    one there, _span_end) holds the citation of lines `first` to `last`, or None. A single line: the last one before
    it, None when one starts at that line (a citation of a declaration's first line is that declaration's, not the
    place of one nested in another). A range: the one whose span holds each of its lines after its first, so a range
    that starts at a declaration's own line or at its decorator line (the line before it, which the extraction
    leaves in the span before) is that declaration's; None when those lines reach the spans of two."""
    lines = sorted({r["line"] for r in located if _record_file(r) and _path(_record_file(r)) == _path(file)
                    and _is_line(r.get("line"))})
    start = first if last <= first else first + 1
    upto = [n for n in lines if n <= start]
    if not upto or (last <= first and upto[-1] == first) or any(start < n <= last for n in lines):
        return None
    return [r for r in located if _record_file(r) and _path(_record_file(r)) == _path(file)
            and r.get("line") == upto[-1]]


def _unrecorded_place(citations: set[tuple[str, int | None, int | None]], declared: set[str],
                      located: list[dict], documented: set[str]) -> dict | None:
    """The unrecorded declaration a form whose own `citations` name no
    declaration of its name is bound to: {"file", "line", "signatureLine":
    None, "unrecorded": True} when they cite exactly one file, which
    `declared` (the files of the name's declarations, as _path reads them)
    does not hold, each inside the span of one declaration `located`
    records there (_enclosing: a line after its first, or a range whose
    lines after its first its span holds), the same for each, of a name
    none of `documented` (the names the form's own places document) gives:
    the place of a declaration nested in that one, such as an MCP tool or a
    route handler a factory function defines, which the recipes do not
    record. Its `file` is the cited one and its `line` that enclosing
    declaration's, so a citation of the nested function's body alone,
    below its own first line, still has it in reach; the judge finds the
    declaration of the name in that declaration's span. None otherwise:
    citations of no file or of two, of a file a declaration of the name is
    in (a stale line in that file stays the record's to compare), with no
    line, of a declaration's first line alone, over the spans of two
    declarations, or in a span no declaration holds or one of a name the
    form's own places document (a line that documents two names: its
    citation is the other name's)."""
    files = {path for path, _, _ in citations}
    if len(files) != 1 or files & declared:
        return None
    [file] = files
    enclosing = set()
    for _, first, last in citations:
        if first is None:
            return None
        outer = _enclosing(located, file, first, last if last is not None else first)
        if outer is None or any(r.get("name") in documented for r in outer):
            return None
        enclosing.add(outer[0]["line"])
    if len(enclosing) != 1:
        return None
    return {"file": file, "line": enclosing.pop(), "signatureLine": None, "unrecorded": True}


def batches(files: list[dict]) -> list[dict]:
    """The plan's `files[]` entries in order, grouped into the batches one judge each takes (#1188): the entry ""
    and an entry of more than BATCH_CHECKS checks each alone, closing the batch before it; any other joins the open
    batch unless that already holds BATCH_FILES files or would pass BATCH_CHECKS checks with it, else opens the
    next. Each batch is {"files": [its entries' files], "checks": the number of their checks}."""
    out: list[dict] = []
    current: dict | None = None
    for group in files:
        count = len(group["checks"])
        if group["file"] == "" or count > BATCH_CHECKS:
            out.append({"files": [group["file"]], "checks": count})
            current = None
            continue
        if current is None or len(current["files"]) >= BATCH_FILES or current["checks"] + count > BATCH_CHECKS:
            current = {"files": [], "checks": 0}
            out.append(current)
        current["files"].append(group["file"])
        current["checks"] += count
    return out


def plan(inventory: list[dict], names: list[str] | None, exports: list[dict], skill_dir: str | None = None,
         others: list[dict] | None = None, internal: list[dict] | None = None, doc_errors: bool = False,
         rebuild: bool = False) -> dict:
    """The comparisons over the signature universe of `names` (the `all`
    set), `exports` and `internal` (the surface's `internalDeclarations`);
    none without a surface (`names` None). A name's records are its
    surface records, else its `internal` entries, so a documented extra's
    check is planned at its declaration. `skill_dir`,
    the skill package, settles which declaration a name the surface records
    in several files is compared with (_check_at), and binds each form whose
    own citations name one declaration of the name, a surface record or one
    of `others` (the surface's `otherDeclarations`), to it (_bindings), a
    place that writes two of its forms that differ giving none of them a
    citation (_shared_places) when the name is declared more than once, and
    the next declaration `exports`, `others` or `internal` records in a
    file ending the span of the one before it (_span_end). A
    name documented in several forms carries the others that list members
    or state a return type as `alternatives` (documented_forms). A
    `method` that gives an `owner` is checked as `{owner}.{name}`
    (method_keys, #1088) when its owner has a record, its `internal` entries
    for a documented extra: where the owner's own check would be, with the
    owner's candidates, its bare name as `member`, each form bound to one of
    the owner's declarations by the citations of its places that name the
    member; the fallback scan's maps leave it out. A name none of whose
    records names a file (a not-located extraction gap, a record whose file
    is blank, or no record at all), a method's when none of its owner's
    does, and none of whose forms is bound gets no check, since no judge has
    a file to read: `notCompared` lists it, sorted (#1061). With
    `doc_errors` (a Deep-tier plan, #1084) each check also carries the
    skill's import lines of its name and its entries' documented members,
    and a documented name with no compared form but with either gets a
    check of its own, which `compared` never counts (_add_doc_checks). With
    `rebuild` (the surface says it is written again before score reads it)
    the plan lists where each of its records and internal declarations is,
    as `declarations`, the internal ones marked: those in a file a check
    names, where its judge reads."""
    names, exports, listed = _less_listed(names, exports, internal)
    forms = _forms_and_places(inventory)
    spots = _places_by_name(inventory)
    shared = _shared_places(inventory)
    methods = method_keys(inventory)
    # The names each place documents, a method's bare name and owner too: a form's citation in the body of one of
    # its own places' names is that name's (_unrecorded_place).
    documented_at: dict[tuple[str, int], set[str]] = {}
    for entry in inventory:
        place = _inventory().parse_at(entry.get("at"))
        if place is not None:
            documented_at.setdefault(place, set()).update(
                n for n in (entry.get("name"), _entry_key(entry), entry.get("owner")) if isinstance(n, str) and n)
    files: dict[str, list[dict]] = {}
    not_compared: list[str] = []
    cited_files: dict[str, list[str]] = {}
    compared = 0
    if names is not None:
        # A documented extra has no surface record: its declarations stand in for them.
        by_name = _records_or_internal(exports, internal)
        others_by_name = _records_by_name(others or [])
        texts = _inventory().skill_markdown_by_path(Path(skill_dir)) if skill_dir is not None else None
        lines = list(texts.values()) if texts is not None else None
        planned = ({name for name in signature_universe(names, exports, internal) & set(forms)
                    if name not in methods}
                   | {key for key, (owner, _) in methods.items() if by_name.get(owner)})
        for name in sorted(planned):
            # A method's check is its owner's (#1088): the owner's records, declarations and candidates.
            owner, member = methods.get(name, (name, name))
            record, candidates = _check_at(owner, by_name.get(owner) or [], skill_dir, lines)
            # A JavaScript declaration the package types in a declaration file: that file's is a candidate too, in a
            # folder the source walk skips when the skill cites it (never for a method).
            typings = any(_declaration_file_stem(_record_file(d)) is not None for d in others_by_name.get(owner) or [])
            cited = None if name in methods else (
                _form_cited_files(member, [at for _, at in forms[name]], spots.get(name, set()), texts)
                if typings and texts is not None else set())
            candidates = _with_typed_candidates(record, candidates, by_name.get(owner) or [],
                                                others_by_name.get(owner) or [], cited)
            check = {"name": name, **({"member": member} if name in methods else {})}
            check.update({
                "line": record.get("line"),
                "signatureLine": record.get("signatureLine"),
                "documented": forms[name][0][0],
            })
            if len(forms[name]) > 1:
                check["alternatives"] = [fields for fields, _ in forms[name][1:]]
            if candidates:
                check["candidates"] = candidates
            bound = (_bindings(member, by_name.get(owner) or [], others_by_name.get(owner) or [],
                               [at for _, at in forms[name]], spots.get(name, set()), texts,
                               shared.get(name, set()), exports + (others or []) + (internal or []),
                               unrecorded=name not in methods, documented_at=documented_at)
                     if texts is not None else [])
            if bound:
                check["bound"] = bound
                if not _record_file(record):
                    own = spots.get(name, set())
                    captions = {cited_file for path, line in own for cited_file, _, _ in _inventory().form_captions(
                        texts.get(path) or [], line, member)}
                    cited_files[name] = sorted(captions | _form_cited_files(member, [list(own)], own, texts))
            # No surface record of the name names a file and no form of it is bound: no judge has a file to read, so
            # it gets no check, and score leaves it out of Signature Accuracy and names it (#1061).
            if not (_record_file(record) or bound):
                not_compared.append(name)
                continue
            compared += 1
            files.setdefault(_record_file(record), []).append(check)
        if doc_errors:
            # A Deep-tier judge compares the skill's import lines and documented members with the source (#1084).
            _add_doc_checks(inventory, signature_universe(names, exports, internal), forms, by_name, files,
                            skill_dir, texts, lines, others_by_name)
        # Last, so that a caption adds to what the checks above compare a form with and changes nothing else (#1315).
        for file, checks in files.items():
            for check in checks if texts is not None else []:
                owner, member = methods.get(check["name"], (None, check["name"]))
                key = owner or member
                _offer_captioned(check, file, [at for _, at in forms.get(check["name"]) or []],
                                 [d for d in _lined_records(by_name.get(key) or []) + (others_by_name.get(key) or [])
                                  if _record_file(d)],
                                 texts, exports + (others or []) + (internal or []), member, owner)
    # The fallback scan's judges compare the names its files export: a method there would count as matching unjudged.
    named_forms = {name: [fields for fields, _ in fs] for name, fs in forms.items() if name not in methods}
    groups = [{"file": f, "checks": checks} for f, checks in sorted(files.items())]
    # The files a check is graded at: its own, its candidates' and its bound forms' (with each one's candidates).
    places = [c for checks in files.values() for check in checks for c in (check.get("candidates") or [])
              + [at for b in check.get("bound") or [] for at in (b, *(b.get("candidates") or []))]]
    read = {_path(f) for f in files} | {_path(_record_file(at)) for at in places}
    return {
        "compared": compared,
        "files": groups,
        "batches": batches(groups),
        "notCompared": sorted({*not_compared, *(listed & set(forms))}),
        # The files the skill cites for a name no record locates: a mismatch in any other one is a namesake's (score).
        **({"citedFiles": cited_files} if cited_files else {}),
        # Built over a surface: each name it could compare has a check or a `notCompared` entry (score's unplanned).
        "overSurface": names is not None,
        # Where score grades a name the rebuilt surface lost: no check holds an undocumented neighbour's line.
        **({"declarations": [{"name": r.get("name"), "file": _record_file(r), "line": r.get("line"), **mark}
                             for found, mark in ((exports, {}), (internal or [], {"internal": True})) for r in found
                             if _path(_record_file(r)) in read]} if rebuild else {}),
        "documentedSignatures": {name: fs[0] for name, fs in named_forms.items()},
        # The fallback scan's alternatives: a name's form n is its nth entry here, as in a check's `alternatives`.
        "documentedAlternatives": {name: fs[1:] for name, fs in named_forms.items() if len(fs) > 1},
    }


def _code_part(line: str, comment: str) -> str:
    """`line` without its comments outside a string: from `comment` (`#`
    or `//`) to its end and, where `comment` is `//`, each `/* ... */` it
    closes (an unclosed one runs to the end)."""
    out, quote, i = [], None, 0
    while i < len(line):
        char = line[i]
        if quote is not None:
            if char == "\\":
                out.append(line[i:i + 2])
                i += 2
                continue
            if char == quote:
                quote = None
        elif char in "'\"`":
            quote = char
        elif line.startswith(comment, i):
            break
        elif comment == "//" and line.startswith("/*", i):
            close = line.find("*/", i + 2)
            if close < 0:
                break
            out.append(" ")
            i = close + 2
            continue
        out.append(char)
        i += 1
    return "".join(out)


def _python_import(lines: list[str], index: int, end: int) -> tuple[int, str, list[str]] | None:
    """(its last line's index, the statement on one line, the names it
    imports by their own names) of a Python `from M import ...` at line
    `index` of `lines`, on that line or as a parenthesized list over the
    lines before `end`; an `as` alias is read by the name it imports, `*`
    names nothing, and a relative module (`.` first) imports no name. None
    for any other line, a comment and an unclosed list included."""
    text, last = _code_part(lines[index], "#"), index
    m = PY_FROM_IMPORT_RE.fullmatch(text)
    if m is None:
        return None
    if m.group(2).lstrip().startswith("("):
        while ")" not in text[m.start(2):]:
            if last + 1 >= end:
                return None
            last += 1
            text += " " + _code_part(lines[last], "#")
        text = text[:text.index(")", m.start(2)) + 1]
        listed = text[text.index("(", m.start(2)) + 1:-1]
    else:
        text = text.split(";", 1)[0]
        listed = m.group(2).split(";", 1)[0]
    statement = " ".join(text.split())
    if m.group(1).startswith("."):
        return last, statement, []
    imported = [words[0] for words in (item.split() for item in listed.split(","))
                if words and IMPORTED_NAME_RE.fullmatch(words[0])]
    return last, statement, imported


def _js_import(lines: list[str], index: int, end: int) -> tuple[int, str, list[str]] | None:
    """(its last line's index, the statement on one line, the names it
    imports by their own names) of a TS/JS `import ... { ... } from "M"` at
    line `index` of `lines`, over the lines before `end` until its
    specifier, a `;` or the next `import`; `type` before a name or the
    braces is read past, an `as` alias by the name it imports, and a
    relative specifier (`.` or `/` first) imports no name. None for any
    other line: a default or namespace import alone, an `import M` and a
    comment."""
    text, last = _code_part(lines[index], "//"), index
    if not JS_IMPORT_START_RE.match(text):
        return None
    while not (JS_SPECIFIER_RE.search(text) or ";" in text):
        if last + 1 >= end or JS_IMPORT_START_RE.match(lines[last + 1]):
            break
        last += 1
        text += "\n" + _code_part(lines[last], "//")
    m = JS_NAMED_IMPORT_RE.match(text)
    if m is None:
        return None
    statement = " ".join(m.group(0).split())
    if m.group(3).startswith((".", "/")):
        return last, statement, []
    imported = []
    for item in m.group(1).split(","):
        words = item.split()
        if len(words) > 1 and words[0] == "type" and words[1] != "as":
            words = words[1:]
        if words and IMPORTED_NAME_RE.fullmatch(words[0]):
            imported.append(words[0])
    return last, statement, imported


def _skill_imports(texts: dict[str, list[str]], names: set[str]) -> dict[str, list[dict]]:
    """{name: [{"at": "<path>:<line>", "statement"}]} for each of `names`
    an import statement of the skill's Markdown `texts` (by path, in their
    order) imports by its own name (_python_import, _js_import): in a fenced
    block past the frontmatter (locate-export-segments.py's fence model, as
    the floor reads a skill) whose language is Python, a TS/JS one or none,
    at the statement's first line, each statement once per name."""
    segments = _inventory()._segments()
    found: dict[str, list[dict]] = {}
    for path, lines in texts.items():
        blocks, _ = segments._fenced_blocks(lines, segments._frontmatter_end(lines))
        for opening, closing, info in blocks:
            language = segments._language(info)
            readers = [reader for family, reader in ((segments.PYTHON, _python_import),
                                                     (segments.JS_FAMILY, _js_import))
                       if not language or language in family]
            index = opening + 1
            while index < closing:
                read = next((r for r in (reader(lines, index, closing) for reader in readers) if r is not None), None)
                if read is None:
                    index += 1
                    continue
                last, statement, imported = read
                for name in dict.fromkeys(imported):
                    if name in names:
                        found.setdefault(name, []).append({"at": f"{path}:{index + 1}", "statement": statement})
                index = last + 1
    return found


def _filled_members(value: object) -> bool:
    """A non-empty list or a non-blank string."""
    return (isinstance(value, list) and bool(value)) or (isinstance(value, str) and bool(value.strip()))


def _documented_members(inventory: list[dict], names: set[str]) -> dict[str, list[dict]]:
    """{name: [{"at", "fields", "properties", "methods"}]} for each of
    `names`: of each inventory entry of the name (no `method`) with a good
    `at` (parse_at), its `at` and the MEMBER_KEYS it fills (_filled_members),
    as given, once per distinct item, in inventory order."""
    members: dict[str, list[dict]] = {}
    for entry in inventory:
        name = entry.get("name")
        if (entry.get("kind") == "method" or not isinstance(name, str) or name not in names
                or _inventory().parse_at(entry.get("at")) is None):
            continue
        filled = {key: entry[key] for key in MEMBER_KEYS if _filled_members(entry.get(key))}
        item = {"at": entry["at"], **filled}
        if filled and item not in members.setdefault(name, []):
            members[name].append(item)
    return members


def _bound_members(members: list[dict], bound: list[dict], places: list[list[tuple[str, int]]],
                   fileless: bool) -> list[dict]:
    """A check's `members` items, each whose `at` is a place of a form the
    check binds (`bound`, form n's places `places[n]`), all those forms bound
    to one declaration, given that declaration's `file` and `line`, so its
    judge compares the item with that declaration, not the check's (a
    homonym's other declaration, say). In a check with no file (`fileless`,
    under the `files[]` entry ""), whose judge has no other declaration to
    read, an item given none is left out."""
    out = []
    for item in members:
        place = _inventory().parse_at(item["at"])
        named = {(b["file"], b["line"]) for b in bound
                 if isinstance(b.get("form"), int) and 0 <= b["form"] < len(places) and place in places[b["form"]]}
        if len(named) == 1:
            [(file, line)] = named
            out.append({**item, "file": file, "line": line})
        elif not fileless:
            out.append(item)
    return out


def _add_doc_checks(inventory: list[dict], universe: set[str], forms: dict, by_name: dict[str, list[dict]],
                    files: dict[str, list[dict]], skill_dir: str | None, texts: dict[str, list[str]] | None,
                    lines: list[list[str]] | None, others_by_name: dict[str, list[dict]] | None = None) -> None:
    """A Deep-tier plan's checks (#1084), in `files` (plan's groups): each
    documented name of the signature `universe` gets the import statements
    of the skill's Markdown `texts` that import it (_skill_imports) as
    `imports` and its entries' documented members (_documented_members) as
    `members`, each only when it has one. A check of the name takes them;
    a name with no compared form (absent from `forms`) gets a check of its
    own, {"name", "line", "signatureLine"} at the record _check_at picks,
    its `candidates` too (with the declaration files that type a
    JavaScript record, _with_typed_candidates, from its surface records and
    `others_by_name`, its `otherDeclarations`), with no `documented`,
    `alternatives` or `bound`,
    in its file's group in name order, and none when that record has no
    file. A name with a form plan gave no check (`notCompared`) gets none.
    A check that binds a form gives each `members` item at that form's
    places its bound declaration (_bound_members)."""
    documented = documented_names(inventory) & universe
    imports = _skill_imports(texts or {}, documented)
    members = _documented_members(inventory, documented)
    checks: dict[str, list[tuple[str, dict]]] = {}
    for file, group in files.items():
        for check in group:
            checks.setdefault(check["name"], []).append((file, check))
    for name in sorted(documented):
        extra = {key: items for key, items in (("imports", imports.get(name)), ("members", members.get(name)))
                 if items}
        if not extra or (name in forms and name not in checks):
            continue
        for file, check in checks.get(name, []):
            own = dict(extra)
            if "members" in own and check.get("bound"):
                own["members"] = _bound_members(own["members"], check["bound"],
                                                [at for _, at in forms.get(name) or []], not file)
            check.update({key: items for key, items in own.items() if items})
        if name in forms:
            continue
        record, candidates = _check_at(name, by_name.get(name) or [], skill_dir, lines)
        if not _record_file(record):
            continue
        candidates = _with_typed_candidates(record, candidates, by_name.get(name) or [],
                                            (others_by_name or {}).get(name) or [])
        check = {"name": name, "line": record.get("line"), "signatureLine": record.get("signatureLine")}
        if candidates:
            check["candidates"] = candidates
        check.update(extra)
        group = files.setdefault(_record_file(record), [])
        group.insert(next((i for i, other in enumerate(group) if other["name"] > name), len(group)), check)


def _extension(file: str) -> str:
    """The lower-case extension of a source path, `/` or `\\` separated."""
    return PurePosixPath(file.replace("\\", "/")).suffix.lower()


def _offered_files(offered: dict[str, list[str]] | None, by_name: dict[str, list[dict]], name: str) -> list[str]:
    """The files a mismatch of `name` may be recorded at, the planned one
    first: the plan's check of `name` (its file, then its candidates') when
    `offered` (read from --plan) holds it, else every file the surface
    records for `name` ("" for a record with none); [] for a name the
    surface lacks (a fallback scan's exports_found name)."""
    if offered is not None and name in offered:
        return offered[name]
    files: list[str] = []
    for record in by_name.get(name) or []:
        if _record_file(record) not in files:
            files.append(_record_file(record))
    return files


def _is_offered_file(files: list[str], file: str) -> bool:
    """Whether `file` is one of `files` (_offered_files), however either writes its path."""
    return _path(file) in {_path(f) for f in files}


def _same_file(one: str, other: str) -> bool:
    """Whether two paths may name one file: the same path, or one the end of
    the other, as an absolute path or a bare file name a judge gives is."""
    one, other = "/" + _path(one), "/" + _path(other)
    return one.endswith(other) or other.endswith(one)


def _files_by_line(entry: dict, result_file: str, item: dict | None, offered: list[dict],
                   records: list[dict]) -> set[str]:
    """The files, other than its result's, of the declarations a mismatch
    `entry` with no `file` can be at. A judge that reads several files for a
    check gives one result, so a mismatch it found in another file needs a
    `file` of its own; left out, the `line` says which file it is when one
    of the declarations its form was compared with stands there: those of
    `offered` (the check's location and candidates) for a form bound to
    nothing or to an unrecorded declaration, the bound `item`'s own for
    another, and the item's `candidates`. None when the result's own file
    holds one of them, or a record of the name (`records`), at that line."""
    own = [] if item is None or item.get("unrecorded") else [item]
    places = [*(own or offered), *((item or {}).get("candidates") or [])]

    def at_line(declarations: list[dict]) -> set[str]:
        return {_path(_record_file(d)) for d in declarations if _record_file(d) and d.get("line") == entry["line"]}

    files = at_line(places)
    return set() if _path(result_file) in files | at_line(records) else files


def _is_line(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _lines_in(exports: list[dict], file: str) -> list[int]:
    """The lines of the surface records in `file`, however either writes its path."""
    return [r["line"] for r in exports
            if _record_file(r) and _path(_record_file(r)) == _path(file) and _is_line(r.get("line"))]


def _declaration_line(by_name: dict[str, list[dict]], name: str, file: str, line: int) -> int:
    """The line `name` is declared at in `file`: of its surface records there
    (the plan's check, or the candidate it offered), the closest one at or
    before the mismatch's `line` (a name declared twice in one file), else
    the first; with none there, the mismatch's own `line`."""
    lines = _lines_in(by_name.get(name) or [], file)
    before = [at for at in lines if at <= line]
    return max(before) if before else min(lines, default=line)


def _closest_candidate(candidates: list[dict], line: int) -> dict:
    """The one of a bound item's `candidates` in one file that a mismatch at
    `line` there is at: the closest one at or before it, else the first."""
    before = [c for c in candidates if _is_line(c["line"]) and c["line"] <= line]
    return max(before, key=lambda c: c["line"], default=candidates[0])


def _next_declaration(exports: list[dict], file: str, line: int) -> int | None:
    """The line of the first surface record in `file` after `line` (an other, an internal or a bound declaration
    included), None when there is none."""
    return min((at for at in _lines_in(exports, file) if at > line), default=None)


def _source_lines(source_root: str, file: str) -> list[str] | None:
    """The lines of `file` under `source_root`, None when it is no readable
    file there (a path that leaves the root included). A line ends at a
    newline, as for the runner: str.splitlines() also ends one at a form
    feed or a U+2028. Only a file with no newline at all ends its lines at
    `\\r`."""
    root = Path(source_root).resolve()
    path = (root / file).resolve()
    try:
        path.relative_to(root)
        text = path.read_bytes().decode("utf-8-sig", errors="replace")
    except (ValueError, OSError):
        return None
    text = text.replace("\r\n", "\n")
    lines = text.split("\n" if "\n" in text else "\r")
    return lines if lines[-1] else lines[:-1]


def _after_parens(text: str, start: int) -> int:
    """The index past the `)` that closes the `(` at `start`, -1 when none does."""
    depth = 0
    for i in range(start, len(text)):
        depth += {"(": 1, ")": -1}.get(text[i], 0)
        if depth == 0:
            return i + 1
    return -1


def _string_end(text: str, start: int) -> int:
    """The index past the string literal whose quote is at `start`: up to the same quote not escaped, the end of
    `text` when none closes it."""
    quote, i = text[start], start + 1
    while i < len(text):
        if text[i] == "\\":
            i += 2
        elif text[i] == quote:
            return i + 1
        else:
            i += 1
    return len(text)


def _lifetime(text: str, i: int, in_angle: bool, extension: str) -> bool:
    """Whether the `'` at `i` starts a Rust lifetime: only in a `.rs` file, `'ident` followed by whitespace, `,`,
    `>`, `+`, `)` or the end, coming after a `&` or a `+` (whitespace aside) or inside a `<...>` (`in_angle`), as
    in `&'a str`, `impl Tr + 'a` and `<'a>`. Any other `'` opens a string, so a TS `Omit<P, 'a,b'>` holds one."""
    return (extension == ".rs" and bool(LIFETIME_RE.match(text, i))
            and (in_angle or text[:i].rstrip()[-1:] in ("&", "+")))


def _opens(text: str, i: int, extension: str) -> bool:
    """Whether the `<` at `i` opens a pair: it follows a letter, a digit, `_`, `$`, `.`, `]` or `>` with no
    whitespace between (`Map<`, `f<T>`, `obj.get<T>`), and a `>` that is not part of `->` or `=>` closes it
    before the bracket pair around it closes or the text ends. Any other `<` is an operator (`x < y`, `1 << 20`,
    `x<3)`)."""
    if i == 0 or not (text[i - 1].isalnum() or text[i - 1] in "_$.]>"):
        return False
    depth, j = 0, i + 1
    while j < len(text):
        ch = text[j]
        if ch in "\"`" or (ch == "'" and not _lifetime(text, j, depth == 0, extension)):
            j = _string_end(text, j)
            continue
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            if depth == 0:
                return False
            depth -= 1
        elif ch == ">" and depth == 0 and text[j - 1] not in "-=":
            return True
        j += 1
    return False


def _levels(text: str, extension: str = "") -> list[int | None]:
    """For each character of `text`, in a file of `extension`, the number of bracket pairs open around it, None
    inside a string literal (its quotes included). `(`, `[` and `{` open a pair, and a `<` opens one only when it
    follows a name, a `.`, a `]` or a `>` with no whitespace between and a `>` that is not part of `->` or `=>`
    closes it before the bracket pair around it closes or the text ends (_opens); any other `<` is an operator
    and nests nothing, so `(path, size=1 << 20, mode)` holds three parameters,
    `(a: boolean = x < y, b: Map<string, number>)` two, and `Map<string, number>` keeps its comma. An opening
    bracket and the one that closes it stand at the level outside them. A closing bracket closes the pair it
    matches and any `<` left open inside it, and a `>` closes only a `<`, never as part of `->` or `=>`. A `"`, a
    backquote or a `'` opens a string (_string_end), except the `'` of a Rust lifetime in a `.rs` file
    (_lifetime)."""
    levels: list[int | None] = []
    stack: list[str] = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch in "\"`" or (ch == "'" and not _lifetime(text, i, bool(stack) and stack[-1] == "<", extension)):
            end = _string_end(text, i)
            levels.extend([None] * (end - i))
            i = end
            continue
        if ch in "([{" or (ch == "<" and _opens(text, i, extension)):
            levels.append(len(stack))
            stack.append(ch)
        elif ch in CLOSERS and CLOSERS[ch] in stack:
            while stack.pop() != CLOSERS[ch]:
                pass
            levels.append(len(stack))
        elif ch == ">" and stack and stack[-1] == "<" and text[i - 1:i] not in ("-", "="):
            stack.pop()
            levels.append(len(stack))
        else:
            levels.append(len(stack))
        i += 1
    return levels


def _split(text: str, separator: str, extension: str = "") -> list[str]:
    """`text` cut at each `separator` outside every bracket pair and string (_levels)."""
    levels = _levels(text, extension)
    cuts = [-1, *(i for i, ch in enumerate(text) if ch == separator and levels[i] == 0), len(text)]
    return [text[a + 1:b] for a, b in zip(cuts, cuts[1:])]


def _encloses(text: str, start: int, extension: str = "") -> bool:
    """Whether the bracket at `start` of `text` opens a pair that the last character of `text` closes."""
    levels = _levels(text, extension)
    return (OPENERS.get(text[start]) == text[-1] and levels[start] == 0 == levels[-1] and len(text) - start > 1
            and all(level is None or level > 0 for level in levels[start + 1:-1]))


def _group(text: str, extension: str = "") -> tuple[int, int] | None:
    """The indices of the `(` and the `)` of the parameter group of `text`: the first pair of parentheses outside
    every bracket pair and string (_levels), before any return arrow there, that is no prefix group. A prefix group
    is one a decorator or a Java annotation writes (the text before it ends with `@name`:
    `@lru_cache(maxsize=None) def f(x)`), one directly followed by another `(` (C++ `operator()(int x)`), or one
    followed, after whitespace, by a name and a `(` (a Go receiver, `func (s *Server) Start(port int)`), unless
    that name is a C or C++ qualifier (`noexcept`, `throw`, `__attribute__`, `requires`, `decltype`: `f(int x)
    noexcept(true)` keeps its group). A `(` after a space is no prefix either (Go's result list,
    `Start(port int) (int, error)`). So a keyword, a name or type parameters before the group are never part of
    it. None when there is no such group: no `(` comes before the return arrow (`make -> X`), or a group does not
    close."""
    levels = _levels(text, extension)
    i = 0
    while i < len(text):
        if levels[i] == 0 and RETURN_ARROW_RE.match(text, i):
            return None
        if text[i] == "(" and levels[i] == 0:
            end = next((j for j in range(i + 1, len(text)) if text[j] == ")" and levels[j] == 0), None)
            if end is None:
                return None
            if not (DECORATED_RE.search(text, 0, i) or PREFIX_GROUP_RE.match(text, end + 1)):
                return i, end
            i = end
        i += 1
    return None


def _signature_parts(sig: str, extension: str = "") -> tuple[str, str]:
    """(the text before the return, its whitespace runs read as one space; the return type it writes, "" for
    none) of a signature, in a file of `extension`. The return follows the parameter group (_group, the one
    _parameters reads), after a `->`, `=>`, `→` or `:`, or, with no group, the first such arrow. A `;` is read as
    any other character."""
    text = sig.strip()
    group = _group(text, extension)
    if group is None:
        arrow = RETURN_ARROW_RE.search(text)
        head, tail = (text[:arrow.start()], text[arrow.end():]) if arrow else (text, "")
    else:
        head, tail = text[:group[1] + 1], re.sub(r"^\s*(?:->|=>|→|:)", "", text[group[1] + 1:])
    return " ".join(head.split()), tail.strip().rstrip("{:").strip()


def _compact(text: str) -> str:
    """`text` with its whitespace runs read as one space, and none beside a character that is no letter, digit
    or `_`, so `{ title }` is `{title}` and `dict[str, Any]` is `dict[str,Any]`."""
    return re.sub(r"\s*([^\w\s])\s*", r"\1", " ".join(text.split()))


def _type_parameters(sig: str, extension: str = "") -> str:
    """The type parameters a signature writes between its name and its parameter group (`<T extends X>`, or
    Python's `[T: int]`), compacted and without a trailing comma; "" for none, or no group."""
    text = sig.strip()
    group = _group(text, extension)
    if group is None:
        return ""
    levels = _levels(text, extension)
    k = len(text[:group[0]].rstrip()) - 1
    if k < 1 or text[k] not in ">]" or levels[k] is None:
        return ""
    j = next((j for j in range(k - 1, -1, -1) if levels[j] is not None and levels[j] <= levels[k]), None)
    if j is None or OPENERS.get(text[j]) != text[k] or levels[j] != levels[k]:
        return ""
    return _compact(text[j + 1:k]).rstrip(",")


def _parameter(text: str, extension: str = "") -> dict:
    """One parameter as _parameters reads it, but for its "by_name" and "receiver": its name is the text before
    the `:` of its type and the `=` of its default (each outside every bracket pair and string; the `=` of `==`,
    `=>`, `<=`, `>=` or `!=` is no default), the whole text when it writes neither, so a parameter in another
    language's order (Go's `id string`) or a destructured one (`{ a, b }`) is read as one name. A Kotlin `vararg`
    keeps its modifier in its name (`vararg args`) and is variadic, as signature-comparison-rules.md reads it."""
    levels = _levels(text, extension)
    at = next((i for i, ch in enumerate(text) if ch == "=" and levels[i] == 0
               and text[i + 1:i + 2] not in ("=", ">") and text[i - 1:i] not in ("=", "!", "<", ">")), None)
    head = text if at is None else text[:at]
    colon = next((i for i, ch in enumerate(head) if ch == ":" and levels[i] == 0), None)
    name = _compact(head if colon is None else head[:colon])
    optional = at is not None or name.endswith("?")
    name = name.rstrip("?")
    key = "**" if name.startswith("**") else "*" if name.startswith("*") else name
    return {"key": key, "name": name, "type": "" if colon is None else _compact(head[colon + 1:]),
            "default": None if at is None else text[at + 1:].strip(), "optional": optional,
            "variadic": key in ("*", "**") or (name.startswith("...") and name not in ELLIPSES)
            or name.startswith("vararg "),
            "ellipsis": name in ELLIPSES and colon is None and at is None}


def _parameters(sig: str, extension: str = "") -> list[dict] | None:
    """The parameters the group of `sig` writes (_group), in a file of `extension`, None when it has no group:
    the group split at its commas outside every bracket pair and string (_levels), so a comma inside a nested
    type, a callback's parameters or a default's string splits nothing, without a bare `*` or `/` marker. Each is
    {"key": its name (_parameter), `*` for any `*args` and `**` for any `**kwargs`, whose names are never
    compared; "name": its name as written; "type": the type it writes, compacted, "" for none; "default": the text
    of its default, None for none; "optional": whether a default or a `?` on its name marks it optional;
    "variadic": whether it is a `*args`, a `**kwargs`, a TS/JS rest `...name` or a Kotlin `vararg`; "ellipsis":
    whether it is an ellipsis item (`...`, `…`), which in a documented list stands for members it does not show and
    in a source's is a C or C++ variadic; "by_name": whether it comes after a `*`
    marker, a bare `*` or a `*args`; "receiver": whether it is the group's first item and a receiver
    (RECEIVER_RE: `self`, `cls`, `&self`, `&mut self`, `mut self`, `this: T`), which _parameter_difference
    drops}. A `sig` that holds a `;` outside every bracket pair and string (shared text before a name's own
    members, an overload set or a usage list joined by `;`) has none either, so it is compared as text, read as
    written: its first group may be a call inside the shared text."""
    text = sig.strip()
    group = _group(text, extension)
    if group is None or len(_split(text, ";", extension)) > 1:
        return None
    params: list[dict] = []
    by_name = False
    for index, item in enumerate(_split(text[group[0] + 1:group[1]], ",", extension)):
        item = item.strip()
        if item in ("", "/"):
            continue
        if item == "*":
            by_name = True
            continue
        param = _parameter(item, extension)
        param.update(by_name=by_name, receiver=index == 0 and bool(RECEIVER_RE.fullmatch(param["name"])))
        by_name = by_name or param["key"] == "*"
        params.append(param)
    return params


def _type_key(text: str, extension: str = "", in_string: bool = False) -> frozenset:
    """A written type, in a file of `extension`, as signature-comparison-rules.md's Equivalent spellings commonly
    reads it: the set of its union's members (cut at each `|` outside every bracket pair and string, and at each
    `/` there, which a table's Type cell writes between types for a `|`: `str / None` is `str | None`; a `/` alone
    in a parameter list is the positional-only marker _parameters skips, and one in a quoted forward reference
    (`in_string`, at any depth) is part of its string), each (its
    base name, the keys of its type arguments, None when it writes none), so `Optional[X]`, `Union[X, None]` and
    `X | None` are one key, and so are `Union[A, B]`, `A | B` and `B | A`. A `typing.`, `collections.abc.` or
    `React.` prefix is dropped, a type's own name written through a module or namespace path matches the bare name
    it ends in (_names_match: `environment.Environment` and `Environment`, while two paths stay two names),
    `typing`'s `List`, `Dict`, `Tuple`, `Set`, `FrozenSet` and `Type` are the
    builtins they alias, a quoted forward reference is the type it quotes outside a TS/JS file (where a quoted
    type is a string literal type), `Array<T>` is `T[]`, `ReadonlyArray<T>` is `readonly T[]`, and a
    parenthesized type is the type inside. A type it reads no other way (a callable's arrow, a literal) is one
    member, its compacted text, and a Python `Literal[...]`'s arguments are values, each its text (_value). Type
    variables renamed consistently, a type alias against the type it names and a union of callables against one
    callable returning the union are different keys: the script cannot see them as one. It cannot see the imports
    either, so a path and the bare name it ends in match even when they name two declarations."""
    members: set = set()
    for part in _split(TYPE_PREFIX_RE.sub("", _compact(text)), "|", extension):
        for member in [part] if in_string else _split(part, "/", extension):
            members |= _member_keys(member.strip(), extension, in_string)
    return frozenset(members)


def _member_keys(text: str, extension: str = "", in_string: bool = False) -> frozenset:
    """The union members (_type_key) one part of a type with no `|` outside brackets stands for."""
    quoted = FORWARD_REFERENCE_RE.fullmatch(text) if extension not in TS_JS_EXTENSIONS else None
    if quoted:
        return _type_key(quoted.group(2), extension, True)
    if text.startswith("(") and _encloses(text, 0, extension):
        return _type_key(text[1:-1], extension, in_string)
    if text.endswith("[]") and len(text) > 2:
        inner = text[:-2].strip()
        if inner.startswith("readonly "):
            return frozenset({("ReadonlyArray", (_type_key(inner[len("readonly "):], extension, in_string),))})
        return frozenset({("Array", (_type_key(inner, extension, in_string),))})
    name = TYPE_NAME_RE.match(text)
    if name and name.end() == len(text):
        return frozenset({(_written_name(text), None)})
    if name and text[name.end()] in "[<" and _encloses(text, name.end(), extension):
        base = _written_name(name.group())
        # a `Literal[...]`'s arguments are values, never types: no path or forward reference is read in them
        values = _final_name(base) == "Literal" and extension not in TS_JS_EXTENSIONS
        args = tuple(frozenset({(_value(arg.strip()), None)}) if values else _type_key(arg, extension, in_string)
                     for arg in _split(text[name.end() + 1:-1], ",", extension) if arg.strip())
        if _final_name(base) == "Optional" and len(args) == 1:
            return args[0] | {("None", None)}
        if _final_name(base) == "Union" and args:
            return frozenset().union(*args)
        return frozenset({(base, args)})
    return frozenset({(text, None)})


def _written_name(name: str) -> str:
    """A type's name (TYPE_NAME_RE) as its key holds it: as written when a module or namespace path leads it, for
    _names_match to read, else with a `typing` alias read as the builtin it aliases (`List` is `list`)."""
    return name if "." in name else TYPING_ALIASES.get(name, name)


def _final_name(name: str) -> str:
    """A type's name (TYPE_NAME_RE) as Equivalent spellings reads it: by its final name when it is written
    through a module or namespace path (DOTTED_NAME_RE), so `environment.Environment` is `Environment` and
    `np.ndarray` is `ndarray`, then a `typing` alias read as the builtin it aliases (`t.List` is `list`)."""
    dotted = DOTTED_NAME_RE.fullmatch(name)
    final = dotted.group(1) if dotted else name
    return TYPING_ALIASES.get(final, final)


def _names_match(name: str, other: str) -> bool:
    """Whether two base names (_member_keys) are one type's, as Equivalent spellings reads a name with or without
    the module or namespace path it is written through: the same name, or a path on one side only and the bare
    name it ends in (_final_name: `environment.Environment` and `Environment`, `t.List` and `list`). Two different
    paths (`a.Foo` against `b.Foo`) are two names, on the strict side, since the script cannot see the imports
    that would say both name one declaration."""
    if name == other:
        return True
    return ("." in name) != ("." in other) and _final_name(name) == _final_name(other)


def _value(text: str) -> str:
    """A `Literal[...]` argument as a value: its text, a string written in either quote read as one (`'a'` and
    `"a"`), so a `.`, `/` or `|` inside a string is part of the value it writes."""
    string = STRING_VALUE_RE.fullmatch(text)
    return f"'{string.group(2)}'" if string else text


def _members_match(documented: tuple, source: tuple) -> bool:
    """Whether two union members (_type_key) are one type: one base name (_names_match) and, unless either side
    leaves its type arguments out (`dict` against `dict[str, Any]`, which compares the base alone), as many
    arguments, each pair one type (_types_match)."""
    (base, args), (other_base, other_args) = documented, source
    if not _names_match(base, other_base):
        return False
    if args is None or other_args is None:
        return True
    return len(args) == len(other_args) and all(_types_match(a, b) for a, b in zip(args, other_args))


def _types_match(documented: frozenset, source: frozenset, subset: bool = False) -> bool:
    """Whether every documented member is a source member (_members_match) and, unless `subset`, every source
    member a documented one. A parameter's own type is compared with `subset`: a documented type that names some
    of the members of the source's union is no difference, one that names a member the source lacks is."""
    if not all(any(_members_match(d, s) for s in source) for d in documented):
        return False
    return subset or all(any(_members_match(d, s) for d in documented) for s in source)


def _literal_type(default: str | None) -> str:
    """The type of a TS/JS literal default (LITERAL_TYPES: `number`, `string`, `boolean` or `bigint`), "" for any
    other default."""
    if default is None:
        return ""
    return next((name for pattern, name in LITERAL_TYPES if pattern.fullmatch(default)), "")


def _count(n: int) -> str:
    return f"{n} parameter" if n == 1 else f"{n} parameters"


def _pair_difference(documented: dict, source: dict, stated: bool, extension: str) -> str | None:
    """Why a documented parameter differs from the source parameter it pairs with, None when it does not: its
    type, where both write one (_types_match with `subset`), or, when the documented list states optionality for
    any member (`stated`), its optionality, a rest or variadic member's aside."""
    if documented["type"] and source["type"] and not _types_match(
            _type_key(documented["type"], extension), _type_key(source["type"], extension), subset=True):
        return (f"`{documented['name']}` is typed `{documented['type']}` in the documented list, "
                f"`{source['type']}` in the source")
    if stated and not documented["variadic"] and documented["optional"] != source["optional"]:
        def word(optional: bool) -> str:
            return "optional" if optional else "required"
        return (f"`{documented['name']}` is {word(documented['optional'])} in the documented list, "
                f"{word(source['optional'])} in the source")
    return None


def _complete_difference(documented: list[dict], source: list[dict], stated: bool, extension: str) -> str | None:
    """Why a documented list that claims to be complete (it writes a type, a default or a `?` for some member)
    differs from the source's, None when it does not: it must write as many parameters, paired in order up to the
    first that either list writes after a `*` marker and by name from there, each pair with one name and no
    _pair_difference."""
    if len(documented) != len(source):
        return f"the documented list writes {_count(len(documented))}, the source {_count(len(source))}"
    first = min(next((i for i, p in enumerate(params) if p["by_name"]), len(params)) for params in (documented, source))
    for n, (d, s) in enumerate(zip(documented[:first], source[:first]), 1):
        if d["key"] != s["key"]:
            return f"parameter {n} is `{d['name']}` in the documented list, `{s['name']}` in the source"
        reason = _pair_difference(d, s, stated, extension)
        if reason:
            return f"parameter {n}: {reason}"
    named = [{p["key"]: p for p in params[first:]} for params in (documented, source)]
    if any(len(keys) != len(documented) - first for keys in named):
        return "a parameter is written twice"
    for key, d in named[0].items():
        if key not in named[1]:
            return f"`{d['name']}`, written after a `*` marker, is not a source parameter"
        reason = _pair_difference(d, named[1][key], stated, extension)
        if reason:
            return reason
    return None


def _partial_difference(documented: list[dict], source: list[dict], stated: bool, bare: bool,
                        extension: str) -> str | None:
    """Why a documented list that does not claim to be complete differs from the source's, None when it does
    not: each member it writes must be a source parameter (`*args` and `**kwargs` by kind), in the source's order
    (a member after a `*` marker on either side by name alone), with no _pair_difference. A list of bare names
    (`bare`) must also leave out only optional source parameters (a default, a `?`, `*args`, `**kwargs`, a rest, a
    Kotlin `vararg`, a C or C++ `...`),
    and, in a file of a language without keyword arguments (POSITIONAL_EXTENSIONS), none before one it writes,
    which shifts a caller's positions. A list holding an ellipsis claims nothing about what it stands for."""
    used: list[int] = []
    last = -1
    for d in documented:
        at = next((i for i, s in enumerate(source) if i not in used and s["key"] == d["key"]), None)
        if at is None:
            return f"`{d['name']}` is not a source parameter"
        if not (d["by_name"] or source[at]["by_name"]):
            if at < last:
                return (f"`{d['name']}` comes before `{source[last]['name']}` in the source, after it in the "
                        "documented list")
            last = at
        used.append(at)
        reason = _pair_difference(d, source[at], stated, extension)
        if reason:
            return reason
    if not bare:
        return None
    for i, s in enumerate(source):
        if i in used:
            continue
        # a source's own `...` item is a C or C++ variadic, optional as signature-comparison-rules.md reads it
        if not (s["optional"] or s["variadic"] or s["ellipsis"]):
            return f"the required source parameter `{s['name']}` is left out"
        later = min((j for j in used if j > i), default=None)
        if extension in POSITIONAL_EXTENSIONS and later is not None:
            return (f"the optional `{s['name']}`, left out before `{source[later]['name']}`, shifts a caller's "
                    f"positions in a `{extension}` file")
    return None


def _parameter_difference(documented_sig: str, source_sig: str, extension: str = "") -> str | None:
    """Why `documented_sig` and `source_sig` do not write the same parameters as signature-comparison-rules.md
    reads them in a file of `extension`, None when they do. When either has no parameter group (_parameters; a
    `;`-joined text has none), the texts before their returns (_signature_parts) are compared, and the reason says
    which side has none.
    Otherwise: the source's leading receiver is dropped, and the documented list's only when the source leads
    with one too, so a documented `(self, a)` against `def f(a)` differs; type parameters both write between the
    name and the group (_type_parameters) must be one text; in a TS/JS file (TS_JS_EXTENSIONS) a source parameter
    with no type and a literal default has that literal's type (_literal_type); a list of bare names (no type,
    default or `?` for any member) or one holding an ellipsis need not write every parameter
    (_partial_difference), an ellipsis written as a member's value in a list with no type (`name=...`, a call's)
    included, which marks that member passed by name and compares no member's optionality, since a call's
    `name=value` claims none; any other list claims to be complete
    (_complete_difference). A keyword or name
    before the group, a type only one side writes, a default's value, a `*` or `/` marker and the names of `*args`
    and `**kwargs` are never compared. The reason names the count, or the parameter (by position or by name) and
    the fact that differs: its name, its order, its type, its optionality, or the type parameters."""
    documented, source = _parameters(documented_sig, extension), _parameters(source_sig, extension)
    if documented is None or source is None:
        if _signature_parts(documented_sig, extension)[0] == _signature_parts(source_sig, extension)[0]:
            return None
        side = ("neither signature has a" if documented is None and source is None
                else "the documented signature has no" if documented is None else "the source signature has no")
        return f"{side} parameter group, so the texts before the return are compared"
    if source and source[0]["receiver"]:
        source = source[1:]
        if documented and documented[0]["receiver"]:
            documented = documented[1:]
    written, other = _type_parameters(documented_sig, extension), _type_parameters(source_sig, extension)
    if written and other and written != other:
        return f"the type parameters differ: documented `{written}`, source `{other}`"
    if extension in TS_JS_EXTENSIONS:
        source = [{**p, "type": _literal_type(p["default"])} if not p["type"] else p for p in source]
    # A bare ellipsis is never a value (signature-comparison-rules.md): in a list that writes no type, a call's,
    # `node_name=...` passes `node_name`, by name, and stands for the arguments the call does not show. A call's
    # `name=value` passes a value and claims no optionality, so no member's optionality is compared there.
    elided = not any(p["type"] for p in documented) and any(p["default"] in ELLIPSES for p in documented)
    if elided:
        documented = [{**p, "default": None, "optional": False, "by_name": True} if p["default"] in ELLIPSES else p
                      for p in documented]
    stated = not elided and any(p["optional"] for p in documented if not p["variadic"])
    members = [p for p in documented if not p["ellipsis"]]
    bare = not any(p["type"] or p["optional"] for p in documented)
    if bare or elided or len(members) < len(documented):
        complete_names = bare and not elided and len(members) == len(documented)
        return _partial_difference(members, source, stated, complete_names, extension)
    return _complete_difference(documented, source, stated, extension)


def _all_inside(source_root: str | None, file: str, line: int, others: list[int], evidence: int) -> bool:
    """Whether the line `evidence` of `file` is the own one of the declaration at `line`: each declaration of `others`
    (lines of the file) between the two is nested in it, indented deeper under `source_root`, and has ended, a line
    after its parameter list and up to `evidence`, a blank one aside, being indented no deeper than it. False with no
    readable source, unless none stands between them."""
    others = [at for at in others if line < at <= evidence]
    lines = _source_lines(source_root, file) if others and source_root is not None else None
    if lines is None:
        return not others

    def depth(number: int) -> int:
        return len(lines[number - 1]) - len(lines[number - 1].lstrip())

    def ended(at: int) -> bool:
        opener = lines[at - 1].find("(")
        text = "\n".join(lines[at - 1:evidence])
        closed = at + text[:_after_parens(text, opener)].count("\n") if opener >= 0 else at
        return any(lines[n - 1].strip() and depth(n) <= depth(at) for n in range(closed + 1, evidence + 1))

    return all(depth(at) > depth(line) and ended(at) for at in others)


def _returns(lines: list[str], number: int, declaration_line: int) -> bool:
    """Whether line `number` (from 1) of `lines` returns: a line after the
    declaration whose text starts with the `return` keyword, or the
    declaration line itself when its own expression body follows its
    parameters there (an arrow function's `=> expr`, a Python
    `def ...: return x`). A type arrow, a callback parameter, a match arm, a
    string or a comment never does."""
    code = lines[number - 1].strip()
    if number != declaration_line:
        return bool(RETURN_START_RE.match(code))
    if TYPE_DECLARATION_RE.match(code):
        return False
    for opener, body in ((PYTHON_DEF_RE.match(code), PYTHON_BODY_RE), (ARROW_OPENER_RE.search(code), ARROW_BODY_RE)):
        end = _after_parens(code, opener.end() - 1) if opener else -1
        if end != -1 and body.match(code, end):
            return True
    return False


def _states_return(text: object, extension: str = "") -> bool:
    """Whether `text`, a `return_type` or the return a documented signature
    writes (_signature_parts), states a return type in a file of
    `extension`, as signature-comparison-rules.md (Annotations) reads it:
    not when it is blank or no text, nor when it is a parenthesized,
    bracketed or braced list of value names (`(nodes, edges)`,
    `[state, setState]`, `{ data, error }`), each item a bare name that
    starts lowercase and is no type name of the file's language
    (LOWERCASE_TYPES; every table for another language or ""). A single
    name (`result`), a list of types (`(str, int)`), a list that writes a
    type among its names and any other text state one."""
    if not isinstance(text, str) or not text.strip():
        return False
    text = text.strip()
    if VALUE_LIST_BRACKETS.get(text[0]) != text[-1]:
        return True
    types = LOWERCASE_TYPES.get(extension, ALL_LOWERCASE_TYPES)
    names = [item.strip() for item in text[1:-1].split(",")]
    return not all(VALUE_NAME_RE.fullmatch(name) and name not in types for name in names)


def contradiction_fact(entry: dict, documented: dict, file: str, declaration_line: int,
                       next_line: int | None = None, source_root: str | None = None) -> str | None:
    """The first fact an annotation-contradicted mismatch rests on that does
    not check, None when each does: the documented entry states a return
    type (a `return_type`, or the return a `documented_sig` writes, that is
    neither blank nor a list of value names: _states_return);
    `documented_sig` and `source_sig` write the same parameters, as the
    comparison rules read them in a file of `file`'s language
    (_parameter_difference, which compares the texts before the return when
    either has no parameter group), read from the form when it gives no
    usage form and lists no parameter (#1025): with no `params` (absent or
    null) it writes no parameter list and claims nothing about parameters,
    so the fact holds whatever `documented_sig` writes before its return,
    and a blank `params` (`""` or `[]`) claims the export takes none, so
    `()` is compared with `source_sig`; `evidence_line` comes
    after the declaration line and before `next_line`, the next surface
    record in the file; and, with `source_root`, that line of `file` under it
    returns (_returns), which alone lets the declaration line itself stand.
    A failed parameter fact quotes the text before each one's return
    (_signature_parts), then says why the two differ."""
    evidence = entry.get("evidence_line")
    extension = _extension(file)
    documented_params, documented_return = _signature_parts(entry["documented_sig"], extension)
    source_params, _ = _signature_parts(entry["source_sig"], extension)
    return_type = documented.get("return_type")
    if not _states_return(return_type, extension) and not _states_return(documented_return, extension):
        return "the documented signature states no return type"
    # A form that gives no usage form and lists no parameter says itself what it claims about parameters (#1025).
    params, usage = documented.get("params"), _gives_usage(documented)
    if params is None and not usage:
        difference = None
    elif _claims_none(documented) and not usage:
        documented_params = "()"
        difference = _parameter_difference(documented_params, entry["source_sig"], extension)
    else:
        difference = _parameter_difference(entry["documented_sig"], entry["source_sig"], extension)
    if difference is not None:
        return f"its parameters differ: documented `{documented_params}`, source `{source_params}`: {difference}"
    if not _is_line(evidence) or evidence < declaration_line:
        return f"evidence_line {json.dumps(evidence)} is before the declaration"
    if next_line is not None and evidence >= next_line:
        return f"evidence_line {evidence} is not before the next declaration in the file, at line {next_line}"
    if source_root is None:
        return None if evidence > declaration_line else (
            f"evidence_line {evidence} is the declaration line, which only --source-root can check")
    lines = _source_lines(source_root, file)
    if lines is None:
        return f"evidence_line {evidence} is in no readable file under --source-root"
    if evidence > len(lines):
        return f"evidence_line {evidence} is past the end of the file ({len(lines)} lines)"
    if not _returns(lines, evidence, declaration_line):
        if evidence == declaration_line:
            return f"evidence_line {evidence}, the declaration line, has no expression body after its parameters"
        return f"evidence_line {evidence} does not start with `return`"
    return None


def grade(difference: str | None, file: str, documented: dict, declared: str | None = None,
          contradiction: str | None = UNCHECKED) -> str:
    """The severity of one mismatch the result reports at `file`. The judge's
    `difference` lowers it only where the script confirms the fact it rests
    on: a parameter-name difference is Low when `declared`, the file the
    plan offered the check at (else `file`), is the mismatch's file and of a
    language with no keyword arguments; an omitted-optional difference on a
    form the inventory marks partial is Info; an annotation-contradicted
    difference is Info when `contradiction`, the fact contradiction_fact
    found failing, is None; every other mismatch is Critical."""
    if difference == "parameter-name":
        at = file if declared is None else declared
        if at.replace("\\", "/") == file.replace("\\", "/") and _extension(at) in POSITIONAL_EXTENSIONS:
            return "Low"
    if difference == "omitted-optional" and _partial(documented):
        return "Info"
    if difference == CONTRADICTED and contradiction is None:
        return "Info"
    return "Critical"


def _gap_record(m: dict) -> dict:
    name, where = m["name"], f"{m['file']}:{m['line']}"
    issue = f"documented `{m['documented_sig']}`, source `{m['source_sig']}`: {m['issue']}"
    remediation = (f"Update the documented signature of `{name}` from `{m['documented_sig']}` "
                   f"to `{m['source_sig']}`, the signature the source defines at `{where}`.")
    if m["severity"] == "Info" and m["difference"] == CONTRADICTED:
        body = f"{m['file']}:{m['evidence_line']}"
        return {
            "severity": "Info",
            "category": "observation",
            "title": f"Annotation contradicted: {name}",
            "source": where,
            "export": name,
            "issue": (f"the source annotates the return of `{name}` otherwise than the skill documents, and its "
                      f"body returns the documented type at `{body}`: {issue}"),
            "remediation": (f"No change to the skill: it documents what `{name}` returns, as `{body}` shows. "
                            f"Report the return annotation at `{where}` upstream, since the body contradicts it."),
        }
    if m["severity"] == "Info":
        return {
            "severity": "Info",
            "category": "observation",
            "title": f"Partial signature: {name}",
            "source": where,
            "export": name,
            "issue": (f"the skill labels its documented form of `{name}` partial, and it leaves out only "
                      f"members the source marks optional: {issue}"),
            "remediation": (f"No change: the documented form of `{name}` is labelled partial and leaves out "
                            f"only optional members of the signature the source defines at `{where}`."),
        }
    if m["severity"] == "Low":
        issue = (f"{issue} (only the parameter names differ, and a caller of a `{_extension(m['file'])}` "
                 "file passes its arguments by position)")
    return {
        "severity": m["severity"],
        "category": "signature-mismatch",
        "title": f"Signature mismatch: {name}",
        "source": where,
        "export": name,
        "issue": issue,
        "remediation": remediation,
    }


def _form_text(form: dict) -> str:
    """A documented form on one line: its usage form, else its parameters and return type (`-> R` alone for a form
    with no `params` that writes a return type)."""
    def text(value: object, sep: str = ", ") -> str:
        return sep.join(str(v) for v in value) if isinstance(value, list) else str(value)
    if _gives_usage(form):
        return text(form["usage_signature"], "; ")
    return_type = form.get("return_type")
    tail = f" -> {text(return_type)}" if isinstance(return_type, (str, list)) and text(return_type).strip() else ""
    params = form.get("params")
    if params is None and tail:
        return tail.lstrip()
    return f"({text('' if params is None else params)}){tail}"


def _sig_text(text: str) -> str:
    """A signature as a mismatch's `documented_sig` and a form compare: whitespace runs as one space, outer parentheses off."""
    text = " ".join(text.split())
    while text.startswith("(") and _after_parens(text, 0) == len(text):
        text = text[1:-1].strip()
    return text


def _quotes(documented_sig: str, form: dict) -> bool:
    """Whether `documented_sig` is the text of `form`: its parameters (a list joined; blank or absent, `()`, for a
    form with no usage form, so `()` never quotes a usage-only form), or one of its usages, whole or before the
    return type it writes, with or without a name or a dotted receiver before its parameter group
    (`run_pipeline(tasks, data)`, `coco.default_env()`: #919); a usage also reads without its dotted receiver or a
    bare leading `.`, its name kept (`default_env()` quotes `coco.default_env()`, and `prune_system(graph=True)`
    quotes `.prune_system(graph=True)`: #1073)."""
    usage = form.get("usage_signature")
    usages = [" ".join(u.split()) for u in (usage if isinstance(usage, list) else [usage]) if isinstance(u, str)]
    texts = {_sig_text(t) for u in usages for t in (u, CALL_RECEIVER_RE.sub("", u, count=1))} - {""}
    params = _sig_text(_field_text(form.get("params")))
    if params or not _gives_usage(form):
        texts.add(params)
    head = _signature_parts(documented_sig)[0]
    named = LEADING_NAME_RE.sub("", head, count=1)
    return bool({_sig_text(documented_sig), _sig_text(head), _sig_text(named)} & texts)


def _usage_quoted(documented_sig: str, form: dict) -> int | str | None:
    """Of a form whose `usage_signature` is a list of several usages, each
    a form of its own: the index of the usage `documented_sig` quotes
    (_quotes), else of the one whose parameter group it writes (each read
    without a name or a dotted receiver before it and without a return,
    so a judge's `(length: string) => string` is `uid(length: string)`),
    else that group's text. None for any other form, whatever its text."""
    usage = form.get("usage_signature")
    usages = [u for u in usage if isinstance(u, str) and u.strip()] if isinstance(usage, list) else []
    if len(usages) < 2:
        return None

    def group(text: str) -> str:
        head = CALL_RECEIVER_RE.sub("", _signature_parts(text)[0], count=1)
        return _sig_text(LEADING_NAME_RE.sub("", head, count=1))

    quoted = next((j for j, u in enumerate(usages) if _quotes(documented_sig, {"usage_signature": u})), None)
    if quoted is None:
        quoted = next((j for j, u in enumerate(usages) if group(u) == group(documented_sig)), None)
    return quoted if quoted is not None else group(documented_sig)


def _form_gap_record(m: dict, index: int, forms: list[dict]) -> dict:
    """_gap_record's record. For a name with several forms its title and Issue name the documented form the mismatch
    concerns, counted from 1, so the ledger keeps one gap per form (its dedupe reads the title, never the Issue)."""
    record = _gap_record(m)
    if len(forms) > 1:
        record["title"] += f" (form {index + 1} of {len(forms)})"
        record["issue"] += f" (documented form {index + 1} of {len(forms)}: `{_form_text(forms[index])}`)"
    return record


def _form_index(name: str, entry: dict, forms: list[dict]) -> tuple[int, bool, list[str]]:
    """(the index of the documented form `entry`, a mismatch of `name`, is
    graded against, whether its label may lower the grade, the notes that
    say why the form or its grading is not the one its `form` names): an
    index past `forms` is `documented`; for a name with several forms, one
    whose text its `documented_sig` is not (_quotes) gives way to the form
    it quotes, else it stays (its title, Issue and bound declaration are
    that form's, #919) and its label lowers nothing: it is graded as a full
    form, with a note when it is not `documented` or is partial."""
    notes = []
    # the judge's own `form`, which a note names even when it is past `forms`
    index = named = entry.get("form") or 0
    if index >= len(forms):
        notes.append(f"a signature mismatch for `{name}` names `form` {index}, no form its check offered "
                     f"(0 to {len(forms) - 1}): graded against `documented`")
        index = 0
    if len(forms) > 1 and not _quotes(entry["documented_sig"], forms[index]):
        quoted = next((j for j, f in enumerate(forms) if _quotes(entry["documented_sig"], f)), None)
        if quoted is not None:
            notes.append(f"a signature mismatch for `{name}` names `form` {named}, whose text its "
                         f"`documented_sig` is not: graded against form {quoted}, the one it quotes")
            return quoted, True, notes
        if index != 0 or _partial(forms[index]):
            notes.append(f"a signature mismatch for `{name}` names `form` {named}, whose text its "
                         f"`documented_sig` is not, nor any other form's: graded against form {index} as a full form")
        return index, False, notes
    return index, True, notes


def _doc_error_problem(item: object, places: dict[str, set[tuple[str, int]]] | None,
                       documented: set[str]) -> str | None:
    """Why a `doc_errors` item (#1084) is dropped, or None for one that
    stands: an object whose DOC_ERROR_FIELDS are non-empty strings, whose
    `at` parses (parse_at) and is, with `places` (read from --plan), a place
    an `imports` or `members` item of its name's check gives, else (no
    --plan) whose name is in `documented`."""
    if not isinstance(item, dict):
        return "is not an object"
    blank = [f"`{field}`" for field in DOC_ERROR_FIELDS
             if not (isinstance(item.get(field), str) and item[field].strip())]
    if blank:
        return f"must give {', '.join(blank)} as a non-empty string"
    name, place = item["name"], _inventory().parse_at(item["at"])
    if place is None:
        return f"gives `at` {json.dumps(item['at'])}, no `<path>:<line>` place"
    if places is not None and place not in places.get(name, set()):
        return (f"puts `{name}` at `{item['at']}`, which no `imports` or `members` item of the plan's check of "
                "the name gives")
    if places is None and name not in documented:
        return f"names `{name}`, which the skill does not document"
    return None


def _doc_error_records(results: list[dict], places: dict[str, set[tuple[str, int]]] | None,
                       documented: set[str]) -> tuple[list[dict], list[str]]:
    """(the gap records, the warnings) of each result's `doc_errors` (#1084):
    the import paths and type members a Deep-tier judge found the skill
    documents otherwise than the source. One Info `observation` titled
    `Not checked by script: {name}` per name and place (its `at` as
    parse_at reads it, its Source), in result order, its Issue joining each
    item's `issue` and `source` with `; `. A list that is absent or null is
    none; a value that is no list, and each item _doc_error_problem refuses,
    is dropped with a warning that names the result's file: it grades
    nothing, so it is never a schema breach."""
    grouped: dict[tuple[str, tuple[str, int]], list[str]] = {}
    warnings = []
    for result in results:
        value, where = result.get("doc_errors"), f"the result for `{result.get('file')}`"
        if value is None:
            continue
        if not isinstance(value, list):
            warnings.append(f"{where}: `doc_errors` must be a list when present (may be empty), not "
                            f"{json.dumps(value)}; the list is dropped")
            continue
        for index, item in enumerate(value):
            problem = _doc_error_problem(item, places, documented)
            if problem is not None:
                warnings.append(f"{where}: doc_errors[{index}] {problem}; the item is dropped")
                continue
            part = f"{item['issue'].strip()} (`{item['source'].strip()}`)"
            parts = grouped.setdefault((item["name"], _inventory().parse_at(item["at"])), [])
            if part not in parts:
                parts.append(part)
    records = [{
        "severity": "Info",
        "category": "observation",
        "title": f"Not checked by script: {name}",
        "source": f"{path}:{line}",
        "export": name,
        "issue": f"the skill documents `{name}` at `{path}:{line}` otherwise than the source: " + "; ".join(parts),
        "remediation": DOC_ERROR_REMEDIATION,
    } for (name, (path, line)), parts in grouped.items()]
    return records, warnings


def score(inventory: list[dict], names: list[str], exports: list[dict], results: list[dict],
          type_names: list[str] | None = None, offered: dict[str, list[str]] | None = None,
          source_root: str | None = None, planned: dict[str, list[dict]] | None = None,
          bound: dict[str, dict[int, dict]] | None = None, not_compared: set[str] | None = None,
          internal: list[dict] | None = None, doc_places: dict[str, set[tuple[str, int]]] | None = None,
          over_surface: bool = False, declarations: list[dict] | None = None,
          other_names: tuple[dict[str, list[str]] | None, list[str] | None] = (None, None),
          places: list[dict] | None = None, cited_files: dict[str, list[str]] | None = None) -> dict:
    """The two categories: Signature Accuracy over the signature universe of
    `names` (the `all` set), `exports` and `internal` (the surface's
    `internalDeclarations`, a name's records when `exports` holds none, as
    in plan, so the files offered and a declaration's line read them), Type
    Coverage over `type_names` when given, else over `names`, by the kinds
    `exports` gives, a name documented under one of its `other_names` (the
    surface's `extraction.otherNames`, with its `members`) included. A fallback scan's exports_found join the
    universe, and `names` when no `type_names` is given. `offered` (read
    from --plan) names the files the plan offered each check at;
    `source_root` (--source-root) is the local tree an
    annotation-contradicted mismatch's `evidence_line` is checked in. A
    mismatch is graded against the documented form its `form` names: of
    documented_forms, or of `planned` (read from --plan) for a name it
    holds, with a warning where the two differ. `bound` (read from --plan,
    #918) gives the declaration each bound form of a name is compared with:
    that form's mismatch is taken at its file and line (a mismatch that
    names no file first reading as one of the file its line gives among
    `places`, load_plan_places', by _files_by_line; an unrecorded
    declaration's at the judge's line when the judge names its file or
    names none at a line no record of the name holds in the result's file;
    when the judge names a file the plan offered the check at instead, or
    names none at the line of a record there, as for a form bound to
    nothing, with a warning: the body the form cites declared no such name;
    when it names a file nothing offered, at the check's location, its
    record's line, with a warning), with a warning when the judge names
    another file, and its line, an unrecorded
    one's aside, bounds the next declaration in that file as a surface
    record's does. A bound declaration joins no
    name, set or count. A method's `{owner}.{name}` (method_keys, #1088) is
    compared when `offered` holds its check, else, with no plan, when its
    owner has a record, its `internal` entries for a documented extra (as
    in plan); its mismatch is offered its owner's files,
    and a bound one is taken at the judge's file and `line`, the member's,
    since its bound declaration is its owner's: with a warning when the
    judge names another declaration's file, and with none when it names a
    file no declaration of the owner is in, the member's own. A name in
    `not_compared` (read from --plan: the names it gave no check, #1061), a
    method's `{owner}.{name}` included, is left out of the compared names
    and named in one warning. With `over_surface` (read from --plan: it
    was built over a surface), a name that is no method's and that the plan
    holds no check for was not on that surface (the provenance-fold rerun
    rebuilt surface.json after it), so no judge read it: it is left out
    too, named in a warning of its own. One the plan holds a check of that the
    rebuilt surface lacks stays compared, as a method's does: its judge
    compared it, so its mismatch is a gap, its declaration and the next one
    read from `declarations` (load_plan_declarations, else `places`), never
    from the rebuilt surface, whose lines are the map's. One both hold is
    read at the rebuilt surface's lines, and an annotation-contradicted
    mismatch whose fact fails there is checked again at `declarations`',
    the lines its judge read, where it holds when each declaration the
    rebuilt one lists before its evidence line is nested in its body
    (_all_inside). Left out too is a name whose
    check is at no file and whose bound forms are all unrecorded
    declarations, unless a
    result reports a mismatch of it at a bound file, at another file the
    skill cites for it (`cited_files`, read from --plan) or at no file it
    names, or lists it in `unrecorded` at a bound
    file (_found_unrecorded): its judge had nothing else to compare with, so
    without either it compared nothing, or a namesake in a file no form of
    it cites, whose mismatch is named in a warning. Each result's
    `doc_errors` items become Info observations after the mismatch records
    (_doc_error_records), each at a place `doc_places` (read from --plan,
    #1084) gives its name, else of a documented name; they change no
    count."""
    bound = bound or {}
    names, exports, listed = _less_listed(names, exports, internal)
    by_name = _records_by_name(exports)
    methods = method_keys(inventory)
    # The declarations the judges read: each the plan lists, else those it offered a check at.
    planned_at = declarations if declarations is not None else places or []
    planned_by = _records_or_internal([d for d in planned_at if not d.get("internal")],
                                      [d for d in planned_at if d.get("internal")])
    # A name's records, a documented extra's declarations standing in for the surface records it lacks.
    records = _records_or_internal(exports, internal)
    # The records a mismatch's files are offered from with no plan: a method's are its owner's, a documented extra's
    # declarations for an owner the surface holds no record of, as plan reads them (#1087).
    offer_by = {**records, **{key: records.get(owner) or [] for key, (owner, _) in methods.items()}}
    # The declarations a line is located among: the surface's records, its internal declarations, and each one a form
    # is bound to (an other declaration only through a binding).
    # An unrecorded one (_unrecorded_place) is not: its line is the enclosing declaration's, not its own.
    bound_at = [{"name": name, "file": at["file"], "line": at["line"]}
                for name, forms in bound.items() for at in forms.values() if not at.get("unrecorded")]
    located = exports + (internal or []) + bound_at
    # A fallback scan reports its own names and types.
    fallback_types = {n for r in results for n in r.get("types_found") or []}
    surface = set(names) | {n for r in results for n in r.get("exports_found") or []}
    documented = documented_names(inventory)
    forms = documented_forms(inventory)
    # A method is compared where the plan holds its check, else where its owner has a record, as plan reads one. One
    # the plan lists in `notCompared` joins too, so it is left out below and named with the other names (#1061).
    held = None if offered is None else set(offered) | (not_compared or set())
    compared = ((surface | signature_universe(names, exports, internal)) & (set(forms) - set(methods))
                | {key for key, (owner, _) in methods.items()
                   if (key in held if held is not None else bool(records.get(owner)))})
    # The fold can also rebuild the surface without a name the plan checked: its judge compared it, so it stays, at the
    # lines the plan gives. The rebuilt surface's are the map's: one inside its body would fail a correct skill.
    kept: set[str] = set()
    if over_surface and offered is not None:
        kept = (set(offered) & set(forms)) - set(methods) - compared
        compared |= kept
        records.update({name: planned_by.get(name, []) for name in kept})
    warnings = []
    for name in sorted(set(forms) & set(planned or {})):
        if planned[name] != forms[name]:
            differ = (f"{len(planned[name])} documented form(s), not the {len(forms[name])} the inventory gives"
                      if len(planned[name]) != len(forms[name]) else "different forms than the inventory gives")
            warnings.append(f"`{name}`: the plan offered {differ}: graded against the plan's")
            forms[name] = planned[name]
    if listed & set(forms):
        warnings.append("Signature Accuracy leaves out `default`, which only an export list in a `.js` file names")
    # No judge read a name the plan gave no check (#1061): counted, it would match.
    left_out = sorted(compared & (not_compared or set()))
    if left_out:
        compared -= set(left_out)
        warnings.append("Signature Accuracy leaves out each documented name the plan gave no check, since no surface "
                        "record of it, or of a method's owner, names a file and no form of it is bound to a "
                        "declaration (such as an extraction gap the runner did not locate): "
                        + ", ".join(f"`{n}`" for n in left_out))
    # A plan built over a surface has a check or a `notCompared` entry for each name it could compare, so a name it
    # holds neither for joined the surface after it: no judge read it, and counted it would match.
    if over_surface and offered is not None:
        unplanned = sorted(n for n in compared if n not in methods and n not in offered)
        if unplanned:
            compared -= set(unplanned)
            warnings.append("Signature Accuracy leaves out each documented name the plan holds no check for, since "
                            "the surface the plan was built over did not hold it (surface.json was rebuilt after "
                            "the plan, as the provenance-fold rerun does), so no judge compared it: "
                            + ", ".join(f"`{n}`" for n in unplanned))
    # A check at no file whose forms are all bound to unrecorded declarations had nothing else to compare them with:
    # unless its judge reported a mismatch of it there or listed where it found it (`unrecorded`), it compared nothing.
    # One that names a file no form of it cites, bound or not (a private namesake the body calls, say), compared
    # another function.
    found, found_notes = _found_unrecorded(results, bound)
    warnings.extend(found_notes)
    unfound: list[str] = []
    if offered is not None:
        reported = {entry["name"] for result in results for entry in result["signature_mismatches"]
                    if entry.get("file") is None or any(_same_file(file, entry["file"]) for file in (
                        *(at["file"] for at in bound.get(entry["name"], {}).values()),
                        *(cited_files or {}).get(entry["name"], [])))}
        unfound = sorted(n for n in compared if n not in methods and bound.get(n) and n not in found.keys() | reported
                         and all(at.get("unrecorded") for at in bound[n].values())
                         and not any(_path(f) for f in offered.get(n, [""])))
        if unfound:
            compared -= set(unfound)
            warnings.append("Signature Accuracy leaves out each documented name no surface record of which names a "
                            "file, whose judge found no declaration of it in the body its forms are bound to (it "
                            "listed none in `unrecorded` and reported no mismatch there), so no judge compared it: "
                            + ", ".join(f"`{n}`" for n in unfound))

    offered_at = _records_by_name(places or [])
    # The files each form's mismatches stand in as the judges give them, and the result objects that give one at a line
    # with no file.
    judged_in: dict[tuple[str, int], set[str]] = {}
    unnamed: dict[tuple[str, int, int], set[int]] = {}
    for number, result in enumerate(results):
        for entry in (e for e in result["signature_mismatches"] if e["name"] in compared):
            form = (entry["name"], _form_index(entry["name"], entry, forms[entry["name"]])[0])
            judged_in.setdefault(form, set()).add(_path(entry.get("file") or result["file"]))
            if entry.get("file") is None:
                unnamed.setdefault((*form, entry["line"]), set()).add(number)

    def failing(entry: dict, form: dict, file: str, line: int, own: bool) -> tuple[int, str | None]:
        """(the line its declaration is read at, the fact contradiction_fact found failing there) of an
        annotation-contradicted mismatch at `file`; `own` says `line` is its form's bound declaration's."""
        def check(by: dict[str, list[dict]], around: list[dict]) -> tuple[int, str | None]:
            at_line = line if own else _declaration_line(by, entry["name"], file, line)
            return at_line, contradiction_fact(entry, form, file, at_line, _next_declaration(around, file, at_line),
                                               source_root)

        if entry["name"] in kept:
            return check(records, planned_at + bound_at)
        at_line, fact = check(records, located)
        # The lines of a rebuilt surface are the map's: one it adds inside the body would fail a correct skill.
        if fact is not None and _lines_in(declarations or [], file):
            start, planned_fact = check(planned_by, planned_at + bound_at)
            if planned_fact is None and _all_inside(source_root, file, start, _lines_in(located, file),
                                                    entry["evidence_line"]):
                fact = None
        return at_line, fact

    def worse(entry: dict, form: dict, item: dict | None, here: str, there: str) -> bool:
        """Whether a mismatch read in the file `there` could be graded worse than `here`, its result's file, or at its
        form's bound `item`: a renamed parameter (Low in a file of POSITIONAL_EXTENSIONS alone), or a contradicted
        annotation whose facts fail there."""
        if entry.get("difference") == "parameter-name":
            return _extension(there) not in POSITIONAL_EXTENSIONS and any(
                _extension(f) in POSITIONAL_EXTENSIONS for f in (here, (item or {}).get("file") or ""))
        own = item is not None and not item.get("unrecorded")
        return (entry.get("difference") == CONTRADICTED
                and failing(entry, form, there, entry["line"], own)[1] is not None)

    def alone(name: str, index: int, file: str) -> bool:
        """Whether form `index` of `name`, with a mismatch taken at `file`, was compared with one declaration: its
        bound one with no `candidates`, or the one file its check was offered at, for a form bound to nothing and for
        one at the check's declarations since the body it cites declares no `name`."""
        at = bound.get(name, {}).get(index)
        if at is not None and (not at.get("unrecorded") or file == _path(at["file"])):
            return not at.get("candidates")
        return len({_path(f) for f in _offered_files(offered, offer_by, name)}) < 2

    graded: dict[tuple, dict] = {}
    for result in results:
        for entry in result["signature_mismatches"]:
            name = entry["name"]
            files = _offered_files(offered, offer_by, name)
            # A mismatch found at one of a check's candidates names that file; any other file is not taken.
            named = entry.get("file")
            # A method's member may be declared in a file no declaration of its owner is in (a Go method of its
            # receiver type, a base class, an object owner's class, a function the owner binds through an import): the
            # file the judge names there is the member's, so its mismatch is taken at that file and the judge's line
            # (#1088).
            elsewhere = name in methods and named is not None and not _is_offered_file(
                [*files, *(decl["file"] for decl in bound.get(name, {}).values())], named)
            if elsewhere:
                files = [*files, named]
            file = _path(named if named is not None and _is_offered_file(files, named) else result["file"])
            line = entry["line"]
            if name not in compared:
                # A namesake's at the judge's own file, with what it read there: a reader can tell it from the function.
                warning = (f"{_path(named)}:{line}: a signature mismatch for `{name}` names no file a form of it "
                           f"cites: not scored, no gap. The judge read `{' '.join(entry['source_sig'].split())}` "
                           f"there: {' '.join(entry['issue'].split())}" if name in unfound else
                           f"{file}:{line}: a signature mismatch for `{name}`, which is no documented signature on "
                           "the source surface: not scored, no gap")
                if warning not in warnings:
                    warnings.append(warning)
                continue
            # The documented form the mismatch is reported for: 0 is `documented`, n the check's nth alternative.
            # A form's own label lowers a grade only for the form the mismatch quotes as `documented_sig`.
            index, quoted, notes = _form_index(name, entry, forms[name])
            # A bound form is compared with its bound declaration alone: its mismatch is taken there (#918). A
            # method's is its owner's, so the mismatch keeps the judge's file and line, the member's (#1088): the
            # bound file with the judge's line would cite a line of another file.
            at = bound.get(name, {}).get(index)
            # A mismatch that names no file at the line of one declaration its form was offered, in a file the result
            # is not for, is that declaration's (a method's line is its member's), unless the judge lists one it found
            # in a body at that line, or two results each give one there.
            others = _files_by_line(entry, result["file"], at, offered_at.get(name) or [], records.get(name) or []) if (
                named is None and name not in methods
                and line not in {listed for _, listed in found.get(name, ())}) else set()
            if (len(others) == 1 and not others & judged_in[(name, index)] and len(unnamed[(name, index, line)]) == 1
                    and not worse(entry, forms[name][index], at, result["file"], *others)):
                [named] = others
                file = named
                warnings.append(f"{result['file']}:{line}: a signature mismatch for `{name}` names no file: read as "
                                f"{named}'s, the one declaration offered for its form {index} at line {line}")
            judged_at = named if named is not None else result["file"]
            taken = strayed = False
            if (at is not None and at.get("unrecorded") and not elsewhere
                    and _path(judged_at) != _path(at["file"])):
                # The lines of the name's surface records in the file the judge reports at: a file-less mismatch at
                # one of them is the check's location's or a candidate's. So is one in a result for a candidate's file,
                # where the check is not, unless it would be graded worse there or the judge lists a declaration it
                # found in that body at that line.
                planned_lines = {r["line"] for r in records.get(name) or [] if _record_file(r)
                                 and _path(_record_file(r)) == _path(judged_at) and _is_line(r.get("line"))}
                body = f"an unrecorded declaration in the body at {_path(at['file'])}:{at['line']}"
                if _is_offered_file(files, judged_at) and (named is not None or line in planned_lines or (
                        _path(judged_at) != _path(files[0])
                        and (_path(at["file"]), line) not in found.get(name, ())
                        and not worse(entry, forms[name][index], at, at["file"], judged_at))):
                    # The body the form cites declares no such name (a call of it there, say): the judge compared
                    # the form with the check's location or a candidate, as for a form bound to nothing, so it is
                    # taken there, and named, since a judge that never read that body reports the same way.
                    warnings.append(f"{result['file']}:{entry['line']}: a signature mismatch for `{name}` names "
                                    f"`{_path(judged_at)}`, though its form {index} is bound to {body}: taken at "
                                    f"`{_path(judged_at)}`, as for a body that declares no `{name}`")
                    at = None
                elif named is not None and not _is_offered_file(files, named) and files and _path(files[0]):
                    # A file nothing offered (a private namesake the body calls, say): taken at the check's location,
                    # its record's line there, as for a form bound to nothing; never at the body's declaration.
                    file = _path(files[0])
                    line = next((r["line"] for r in _lined_records(records.get(name) or []) if _record_file(r)
                                 and _path(_record_file(r)) == file and _is_line(r.get("line"))), line)
                    warnings.append(f"{result['file']}:{entry['line']}: a signature mismatch for `{name}` names "
                                    f"`{named}`, no file the plan offered its check at, though its form {index} is "
                                    f"bound to {body}: recorded at the check's location, {file}:{line}")
                    at, taken = None, True
            if at is not None and not elsewhere:
                judged = _path(named if named is not None else result["file"])
                # A mismatch the judge reports at one of the bound item's candidates (a JavaScript declaration or the
                # declaration file that types it, #1354, or one a caption cites, #1315) is taken there, at its line.
                beside = [c for c in at.get("candidates") or [] if _path(c["file"]) == judged]
                among = [] if name in methods else beside
                if among:
                    pick = _closest_candidate(among, line)
                    file, line = judged, pick["line"] if _is_line(pick["line"]) else line
                elif name in methods:
                    file = judged
                elif at.get("unrecorded") and (judged == _path(at["file"]) or named is None):
                    # The judge found the unrecorded declaration in the file the form cites, or gave no file at a line
                    # no record of the name holds there: its line stands, in that file.
                    file = _path(at["file"])
                    # A judge that gave no file may have read one of the check's declarations, at a line off by a few:
                    # not at a line where it lists a declaration it found in that body.
                    strayed = judged != file and (file, line) not in found.get(name, ())
                    if judged != file:
                        warnings.append(f"{result['file']}:{entry['line']}: a signature mismatch for `{name}` names "
                                        f"no file, and its form {index} is bound to an unrecorded declaration in "
                                        f"the body at {file}:{at['line']}: recorded at {file}:{line}")
                    judged = file
                else:
                    file, line = _path(at["file"]), at["line"] if _is_line(at["line"]) else line
                if judged != _path(at["file"]) and not beside:
                    held = (f"the declaration at {file}:{line}: recorded there" if name not in methods
                            else f"its owner's declaration in {_path(at['file'])}: recorded at {file}:{line}")
                    warnings.append(f"{result['file']}:{entry['line']}: a signature mismatch for `{name}` names "
                                    f"`{judged}`, but its form {index} is bound to {held}")
            elif named is not None and not _is_offered_file(files, named) and not taken:
                warnings.append(f"{result['file']}:{entry['line']}: a signature mismatch for `{name}` names "
                                f"`{named}`, no file the plan offered its check at: recorded at "
                                "the result's file")
            for note in notes:
                if f"{file}:{line}: {note}" not in warnings:
                    warnings.append(f"{file}:{line}: {note}")
            form = forms[name][index]
            if not quoted:
                # A text that quotes no form never earns that form's partial label (#919).
                form = {f: v for f, v in form.items() if f != "signature_form"}
            # Compared with several declarations, a mismatch with no file can be any one's: two that tell of another
            # line, signature or evidence are never one declaration reported twice.
            apart = () if entry.get("file") is not None or (alone(name, index, file) and not strayed) else (
                entry["line"], entry["source_sig"], json.dumps(entry.get("evidence_line")))
            # Each usage of a list is a form of its own: one key per documented text.
            key = (name, file, line, index, _sig_text(entry["documented_sig"]), apart)
            difference = entry.get("difference")
            # Graded at the file only when the plan offered it (a bound form its declaration's): never Low at a
            # namesake it did not offer.
            if at is not None:
                declared = file
            else:
                declared = (file if _is_offered_file(files, file) else files[0]) if files else None
            # The facts of an annotation-contradicted mismatch, checked once and handed to grade().
            fact = None
            if difference == CONTRADICTED:
                at_line, fact = failing(entry, form, file, line, at is not None)
                warning = (f"{file}:{at_line}: the mismatch for `{name}` is tagged {CONTRADICTED}, but {fact}: "
                           "graded as an untagged mismatch (Critical)")
                if fact is not None and warning not in warnings:
                    warnings.append(warning)
            severity = grade(difference, file, form, declared, fact)
            # Every entry is graded: one declaration reported twice against one form keeps its most severe grade.
            if key in graded and GRADES.index(graded[key]["severity"]) <= GRADES.index(severity):
                continue
            graded[key] = {"name": name, "file": file, "line": line,
                           "source_sig": entry["source_sig"], "documented_sig": entry["documented_sig"],
                           "issue": entry["issue"], "difference": difference, "severity": severity}
            if difference == CONTRADICTED:
                graded[key]["evidence_line"] = entry.get("evidence_line")
    # A check that offered several files keeps one mismatch per form, its least severe (the closest candidate),
    # whatever text the judge wrote it in at each (#1354); a bound form was offered its one declaration, or
    # several (its `candidates`, #1354, #1315), whose least severe stands too, as at the check's declarations for one
    # whose body declares no such name. One recorded in the body only for want of a `file` can be at one of those, so it
    # is one of them, unless the judge lists a declaration it found there at that line. Each form's mismatch stands on
    # its own.
    def order(item: tuple) -> tuple:
        (_, _, _, index, text, apart), m = item
        return m["file"], m["line"], m["name"], index, text, apart

    def captioned(item: tuple) -> bool:
        """Whether the mismatch is at a declaration that only a caption offered its form."""
        (name, _, _, index, _, _), m = item
        at = bound.get(name, {}).get(index) or {}
        here = [c for c in at.get("candidates") or [] if _path(c["file"]) == _path(m["file"])]
        return bool(here) and "caption" in _closest_candidate(here, m["line"])

    standing, worst, closest = [], {}, {}
    for key, m in sorted(graded.items(), key=order):
        # one per form, whatever text the judge wrote it in (its name or none, a `:` or a `=>` return): a usage of a
        # list is a form of its own, the one its text quotes, and so is a text that quotes no form of a name with
        # several, which _form_index graded against its `form` or `documented` for want of one (#1354)
        own = forms[m["name"]]
        usage = _usage_quoted(m["documented_sig"], own[key[3]])
        if usage is None and len(own) > 1 and not _quotes(m["documented_sig"], own[key[3]]):
            usage = ("text", key[4])
        bucket = (m["name"], key[3], usage)
        if not key[5] and alone(m["name"], key[3], m["file"]):
            standing.append((key, m))
            continue
        # one declaration reported twice against one form, in two texts, keeps its most severe grade there
        where = (bucket, m["file"], m["line"], key[5])
        if where not in worst or GRADES.index(m["severity"]) < GRADES.index(worst[where][1]["severity"]):
            worst[where] = (key, m)
    # on a tie, a declaration the form is compared with whatever its caption cites goes first (#1315)
    for (bucket, *_), (key, m) in sorted(worst.items(), key=lambda item: (captioned(item[1]), order(item[1]))):
        if bucket not in closest or GRADES.index(m["severity"]) > GRADES.index(closest[bucket][1]["severity"]):
            closest[bucket] = (key, m)
    standing = sorted([*standing, *closest.values()], key=order)
    mismatches = [m for _, m in standing]

    # A Low or an Info mismatch is a caller-invisible difference: it still matches.
    wrong = {m["name"] for m in mismatches if m["severity"] == "Critical"}
    if compared:
        signature_accuracy = round2((len(compared) - len(wrong)) / len(compared) * 100)
    else:
        signature_accuracy = 100.0
        warnings.append("no documented signature is on the source surface: Signature Accuracy has "
                        "nothing to compare and scores 100")

    def kind_of(name: str) -> str | None:
        if name in fallback_types:
            return "type"
        return next((r.get("kind") for r in by_name.get(name, []) if r.get("kind")), None)

    pool = surface if type_names is None else set(type_names)
    types = {n for n in pool if kind_of(n) in TYPE_KINDS}
    # A name the stale-scope guard restored (#913) or the extraction recorded with no kind, such as an extraction gap
    # (#1020), may be a type when the provenance map gives it none at its file: Type Coverage leaves it out and names
    # it, never lowering the score. A per-file name outside its result's types_found is no type.
    kindless = sorted(n for n in pool - fallback_types if kind_of(n) is None
                      and any(r.get("origin") in ("restored", "extraction") for r in by_name.get(n, [])))
    covered = set(_inventory().counted_names(inventory, *other_names, pool).values())
    documented_types = types & covered
    if types:
        type_coverage = round2(len(documented_types) / len(types) * 100)
    else:
        type_coverage = 100.0
    if kindless:
        warnings.append("Type Coverage leaves out each name the stale-scope guard restored or the extraction "
                        "recorded with no kind, such as an extraction gap (the provenance map, when one is given, "
                        "gives it no kind Type Coverage reads at its file): "
                        + ", ".join(f"`{n}`" for n in kindless))
    elif not types:
        warnings.append("the source surface has no interface, type alias, enum or class: Type "
                        "Coverage has nothing to cover and scores 100")

    # Each reading the rules leave open that a judge's result rests on (#1021), once, in result order: it grades
    # nothing, so a malformed item is dropped with a warning (validate-inventory.py's drop_undecided), and render
    # lists the rest under Borderline Calls.
    undecided = []
    for result in results:
        warnings.extend(f"the result for `{result.get('file')}`: {problem}"
                        for problem in _inventory().drop_undecided(result))
        for item in result.get("undecided") or []:
            if item not in undecided:
                undecided.append(item)
    # A Deep-tier judge's import and member errors (#1084): Info observations that grade nothing.
    doc_records, doc_notes = _doc_error_records(results, doc_places, documented)
    warnings.extend(doc_notes)

    return {
        "valid": True,
        "signatureAccuracy": signature_accuracy,
        "matchingSignatures": len(compared) - len(wrong),
        "totalDocumented": len(compared),
        "comparedNames": sorted(compared),
        "typeCoverage": type_coverage,
        "documentedTypes": len(documented_types),
        "totalTypes": len(types),
        "missingTypes": sorted(types - covered),
        "mismatches": mismatches,
        "gapRecords": [_form_gap_record(m, key[3], forms[m["name"]]) for key, m in standing] + doc_records,
        "warnings": warnings,
        "undecided": undecided,
    }


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _write_json(path: str, payload) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, ensure_ascii=False)
    if isinstance(payload, dict) and payload.get("declarations"):
        # The step opens the plan, so each of its declarations takes one line. No string holds the raw newline.
        rows = ",\n".join("    " + json.dumps(d, ensure_ascii=False) for d in payload["declarations"])
        text = json.dumps({**payload, "declarations": None}, indent=2, ensure_ascii=False).replace(
            '\n  "declarations": null', f'\n  "declarations": [\n{rows}\n  ]', 1)
    target.write_bytes((text + "\n").encode("utf-8"))


def _is_file(path: Path, other: Path) -> bool:
    """Whether `path` is the file `other` (resolved): a path that cannot be resolved, such as a link loop, is not."""
    try:
        return path.resolve() == other
    except (OSError, RuntimeError):
        return False


def _identity(path) -> tuple[int, int] | None:
    """The device and inode of the file `path` names, links followed: None when it cannot be read (missing, behind
    a folder that cannot be searched, a link loop) or its file system gives no inode."""
    try:
        found = os.stat(path)
    except (OSError, ValueError):
        return None
    return (found.st_dev, found.st_ino) if found.st_ino else None


def write_judge_files(output: str, planned: dict) -> tuple[list[str | None], list[str]]:
    """Write each `batches[]` entry's `files[]` entries, unchanged, as a JSON list in `judge-<n>.json` beside
    `output`, <n> from 1, the batch file its judge reads, and remove each `judge-<n>.json` there whose <n> the plan no
    longer has and every `signatures-<n>.txt`, an answer to an earlier plan that must not stand for this one's, and
    nothing else. Returns each batch's file, None for one not written (a file of that name left by an earlier plan
    removed with it), and a warning for each file not written or not removed: the plan stands, and the step gives such
    a batch's judge its entries, or saves its answer over the old one, as it did before batch files.

    Each is written to a temporary name beside it, then moved onto its name, so whatever file had that name (a
    link, a hard link, a FIFO, a read-only file) is replaced and never written through; Windows refuses to replace a
    read-only file, which is a warning there. The plan is known by its device and inode, whatever path or case names
    it, or by its resolved path where its file system gives no inode."""
    folder, plan_file = Path(output).parent, Path(output).resolve()
    plan_id = _identity(output)

    def is_plan(path: Path) -> bool:
        return _identity(path) == plan_id if plan_id else _is_file(path, plan_file)

    paths: list[str | None] = []
    warnings: list[str] = []
    start = 0
    for n, batch in enumerate(planned["batches"], 1):
        group = planned["files"][start:start + len(batch["files"])]
        start += len(batch["files"])
        target = folder / f"judge-{n}.json"
        # Never a batch file's name, so the stale scan below leaves one a crash left.
        temporary = folder / f".judge-{n}.json.{os.getpid()}.{os.urandom(4).hex()}.tmp"
        try:
            if is_plan(target):
                raise OSError("it is the --output file")
            with open(temporary, "xb") as handle:
                handle.write((json.dumps(group, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
            os.replace(temporary, target)
            paths.append(str(target))
        except OSError as error:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            paths.append(None)
            warnings.append(f"{target}: not written ({error}): batch {n}'s judge is given its entries in its prompt")
            if not is_plan(target):
                try:  # a batch file of an earlier plan must not stand for this batch
                    target.unlink(missing_ok=True)
                except OSError:
                    pass
    for n in range(1, len(paths) + 1):  # by name, so also in a folder that cannot be listed
        answer = folder / f"signatures-{n}.txt"
        try:
            if is_plan(answer):
                raise OSError("it is the --output file")
            if not answer.is_symlink() and answer.is_dir():
                raise OSError("it is a folder")
            answer.unlink(missing_ok=True)
        except OSError as error:
            warnings.append(f"{answer}: not removed ({error}): it is no answer to this plan, so batch {n}'s judge "
                            "returns its array, to be saved over it")
    try:
        stale = sorted(child for child in folder.iterdir()
                       if (m := JUDGE_FILE.fullmatch(child.name) or ANSWER_FILE.fullmatch(child.name))
                       and int(m.group(1)) > len(paths))
    except OSError as error:
        return paths, [*warnings, f"{folder}: not read ({error}): a file of an earlier plan's batch may be left"]
    for child in stale:
        try:  # a link is tested first (lstat), so a target that cannot be read cannot end plan
            if is_plan(child) or (not child.is_symlink() and child.is_dir()):
                continue
            child.unlink()
        except OSError as error:
            warnings.append(f"{child}: not removed ({error}): no batch of this plan has that number")
    return paths, warnings


def _cmd_plan(args: argparse.Namespace) -> tuple[dict, int]:
    inventory = load_inventory(args.inventory)
    names, exports, others, internal, rebuild = (None, [], [], [], False)
    if args.surface is not None:
        _, exports, names = load_surface(args.surface, args.surface_set)
        others = load_other_declarations(args.surface)
        internal = load_internal_declarations(args.surface)
        denominator = _read_json(args.surface, "--surface").get("denominator")
        rebuild = isinstance(denominator, dict) and bool(denominator.get("rebuild"))
    if args.skill_dir is not None:
        if not args.skill_dir.strip():
            raise InputError("--skill-dir is empty: pass the skill package (the folder that holds SKILL.md)")
        _read_text(str(Path(args.skill_dir) / "SKILL.md"), "--skill-dir")
    elif args.doc_errors:
        raise InputError("--doc-errors needs --skill-dir: pass the skill package whose import lines the checks carry")
    out = plan(inventory, names, exports, args.skill_dir, others, internal, args.doc_errors, rebuild)
    if args.output:
        _write_json(args.output, out)
        judge_files, warnings = write_judge_files(args.output, out)
        # The step reads the plan from the file, so stdout gives only its counts and the path (#1018).
        return {"compared": out["compared"], "files": len(out["files"]),
                "checks": sum(len(group["checks"]) for group in out["files"]), "batches": len(out["batches"]),
                "documented": len(out["documentedSignatures"]), "output": args.output, "judgeFiles": judge_files,
                "warnings": warnings}, 0
    return out, 0


def _cmd_score(args: argparse.Namespace) -> tuple[dict, int]:
    if args.source_root is not None and not (args.source_root.strip() and Path(args.source_root).is_dir()):
        raise InputError(f"--source-root {args.source_root!r} is no folder: pass the local source tree the judges read")
    inventory = load_inventory(args.inventory)
    chosen, exports, names = load_surface(args.surface, args.surface_set)
    results, violations, responses = load_results(args.results or [])
    # Each batch's response against its own batch, beside any schema breach, so one exit 2 lists both (#1188).
    if args.plan is not None:
        violations += plan_left_out(args.plan, responses)
    if violations:
        for path in (args.output, args.gaps_output):
            if path:
                Path(path).unlink(missing_ok=True)
        return {"valid": False, "violations": violations}, 2
    offered = load_plan(args.plan) if args.plan is not None else None
    planned = load_plan_forms(args.plan) if args.plan is not None else None
    bound = load_plan_bound(args.plan) if args.plan is not None else None
    not_compared = load_plan_not_compared(args.plan) if args.plan is not None else None
    doc_places = load_plan_doc_places(args.plan) if args.plan is not None else None
    over_surface = load_plan_over_surface(args.plan) if args.plan is not None else False
    declarations = load_plan_declarations(args.plan) if args.plan is not None else None
    out = score(inventory, names, exports, results, None if args.surface_set == "all" else chosen, offered,
                args.source_root, planned, bound, not_compared, load_internal_declarations(args.surface), doc_places,
                over_surface, declarations, load_other_names(args.surface),
                load_plan_places(args.plan) if args.plan is not None else None,
                load_plan_cited_files(args.plan) if args.plan is not None else None)
    if args.output:
        _write_json(args.output, out)
    if args.gaps_output:
        _write_json(args.gaps_output, out["gapRecords"])
    if not args.output:
        return out, 0
    # The step reads the scores from the file, so stdout gives each field, a list as its length, and the path (#1063).
    return {**{key: len(value) if isinstance(value, list) else value for key, value in out.items()},
            "output": args.output}, 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="score-signatures",
        description="Signature Accuracy and Type Coverage from schema-checked per-file results.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("plan", help="the signature comparisons for the subagents to make")
    p.add_argument("--inventory", required=True, help="the validated inventory file")
    p.add_argument("--surface", help="load-coverage-inputs.py surface output")
    p.add_argument("--surface-set", default="all",
                   help="a surface name set, which must exist (default: all); the plan compares the signature "
                        "universe whichever set it names")
    p.add_argument("--skill-dir", help="the skill package under test: its citations pick the declaration of a name "
                                       "the surface records in several files, and bind each form whose own "
                                       "citations name one declaration of its name to it")
    p.add_argument("--doc-errors", action="store_true",
                   help="a Deep-tier plan, with --skill-dir: give each check the skill's import lines of its name and "
                        "its entries' documented members, and a documented name with no compared form but with "
                        "either and a record with a file a check that `compared` does not count")
    p.add_argument("--output", help="write the plan to this file and print only its summary")
    p.set_defaults(func=_cmd_plan)

    p = sub.add_parser("score", help="the two category scores and the mismatch gap records")
    p.add_argument("--inventory", required=True, help="the validated inventory file")
    p.add_argument("--surface", required=True, help="load-coverage-inputs.py surface output")
    p.add_argument("--surface-set", default="all",
                   help="the surface name set Type Coverage counts (default: all)")
    p.add_argument("--plan", help="the plan's output: the files each check offered a mismatch at, the "
                                  "declaration each bound form's mismatch is taken at, and the names it gave no "
                                  "check, which Signature Accuracy leaves out")
    p.add_argument("--source-root", help="the local source tree the judges read: an annotation-contradicted "
                                         "mismatch's evidence_line must start with `return` there, or be the "
                                         "declaration line with its expression body")
    p.add_argument("--results", action="append", help="a subagent result file (repeatable)")
    p.add_argument("--output", help="write the scores to this file and print only their summary")
    p.add_argument("--gaps-output", help="write the gap ledger records to this file")
    p.set_defaults(func=_cmd_score)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        out, code = args.func(args)
    except (InputError, ImportError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(out, indent=2))
    return code


def _force_utf8(*streams) -> None:
    """Reconfigure stdout and stderr to UTF-8, keeping each stream's error handler.

    A Windows console pipes them as cp1252, which cannot print every character
    of the --help text, so --help would stop with UnicodeEncodeError.
    """
    for stream in streams:
        if hasattr(stream, "reconfigure"):
            errors = getattr(stream, "errors", None)
            if errors is None:
                stream.reconfigure(encoding="utf-8")
            else:
                stream.reconfigure(encoding="utf-8", errors=errors)


if __name__ == "__main__":
    _force_utf8(sys.stdout, sys.stderr)
    sys.exit(main())
