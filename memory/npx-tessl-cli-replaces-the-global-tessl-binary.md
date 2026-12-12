---
created: "2026-12-12 23:15"
session: "b09eb153-81d7-4d19-9a89-d1278a841d8f"
---

# npx @tessl/cli replacing the global tessl binary

`npx -y @tessl/cli@0.129.0 ...` is not a side-by-side run of another tessl: the npm package's launcher (`bin/tessl.js`, `prepareBinary` and `updateBinaryAtomic`) downloads the binary into `$XDG_DATA_HOME` or `~/.local/share/tessl/versions/` and, when the run is not interactive, installs it as `~/.local/bin/tessl`, replacing the global tessl (here 0.111.0, a symlink to `tessl-0.111.0-linux-x64`). The w1-small lane of the post-13.0.0 run found this on 2026-12-12 while capturing 0.129.0 error fixtures for `skf-tessl-review.py`, and avoided it: it downloaded the 0.129.0 tarball, checked it against `install.tessl.io`'s `SHA256SUMS`, and ran the binary only under an empty `HOME` in its scratch folder, after which `readlink -f ~/.local/bin/tessl` still named 0.111.0. So capture or test a different tessl version only with `HOME` (and `XDG_DATA_HOME`) pointed at an empty folder, and upgrade the global tessl only on purpose (`tessl cli update`). The same run found no Tessl login on this machine (no credential file, nothing in the keyring), so live Tessl Review checks need the maintainer to sign in first.
