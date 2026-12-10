# BMAD v7 config resolver (vendored for tests)

SKF 13 reads its config only through BMAD v7's resolver. CI has no BMAD
install, so the tests copy these two files into each fixture project's
`_bmad/scripts/` folder (see `v7_project.py`).

## Source

- Repository: `bmad-code-org/BMAD-METHOD` (<https://github.com/bmad-code-org/BMAD-METHOD>)
- Folder: `skills/core-tools/bmad/scripts`
- Tag: `v7.2.1` (commit `5b9138e610fb5f9d16e302b4be3f5f031f440864`)

| File | Upstream sha256 at v7.2.1 |
|---|---|
| `resolve_config.py` | `21ea0e19cc36f5acfad5676184f9c88a54bb55f04fa51da09f2e47f50be07289` |
| `config_utils.py` | `2b3509a3e0875be146a5b2791a4eee30919abe2bf11856f2556aba2d84cdbbed` |

## Local edit

`config_utils.py` is the upstream file unchanged. `resolve_config.py` has
one change: the docstring of `write_json_stdout` (line 70) used an em dash
(U+2014), which this repository does not allow, and now uses a colon. Its
sha256 here is `fa1ab3bb00bc92581db5c7995513efa76138ff648e5e1686ed8156c2df0435e9`.

## License

The vendored files are under the MIT License of BMAD-METHOD:

```text
MIT License

Copyright (c) 2025 BMad Code, LLC

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

BMad, BMad Method and BMAD-METHOD are trademarks of BMad Code, LLC.
