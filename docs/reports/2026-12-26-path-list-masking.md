# Post-mortem: `02` masked only the first path of a list of paths (#98)

**Summary.** `scripts/02_redact_normalize.py` wrote a local path out unmasked when it stood right after another path, joined to it by `;`, `:`, `#` or `,` (`PYTHONPATH="a;b"`, a `PATH` of home folders, `sed 's#a#b#'`, `-Path a.py,b.py`). The first path of the list became `<REPO>` or `<WORKSPACE>`; every later one, with the folder name of the repository or of the OS user in it, stayed as it was. A path whose separators are escaped for sed (`D:\/Github\/...`) was not matched at all. Both gaps had been in the file since its first commit (`54876e0`, 2026-12-22). Fixed in `65d1b9c` and `8babc56` (#98) by masking until no path is left and by taking `\/` as a separator. Owner: the coding agent of the session of 2026-12-26.

## Symptom

No failing run and no failing test. After the first normalisation of this branch, a scan of `data/interim/full_normalized_v7_translated.jsonl` for a drive letter followed by `Github` found 25 places, all in `Bash` and `PowerShell` calls and their results. Reproduced with `redact_text()`:

```
PYTHONPATH="D:/Github/acme-shop;D:/Github/acme-shop/tests/cpu" uv run pytest
-> PYTHONPATH="<REPO>/acme-shop;D:/Github/acme-shop/tests/cpu" uv run pytest
```

## Root cause

Each of the three path patterns ends in `_PATH_TAIL` and captures it as group 1 (`scripts/02_redact_normalize.py:139-150`). The tail is a run of segments, each a separator followed by `[^\s\"'`<>|\\]+`. That class leaves out whitespace, quotes and a few shell characters, and nothing else: `;`, `:`, `#` and `,` are in it. So for `D:/Github/a;D:/Github/a/tests` the tail of the first match runs through the `;` and on to the end of the second path.

The replacement was `"<REPO>" + _norm_slashes(m.group(1))`, one `subn()` call for each pattern (`redact_text()`, on `main` at lines 224-237). The tail is written back as it was matched, so the second path came out unchanged, and `subn()` does not look again at text that it has already consumed.

The sed case is a second, separate gap: the separator after the drive letter was `(?:\\+|/)`, one or more backslashes **or** one slash. `D:\/Github` has a backslash and then a slash, which is neither.

## Why it produced no visible symptom

The output is valid text and the hit counter still rises by one for the list. Nothing downstream needs a path to be masked, so nothing fails.

A user name that was left this way never reached a built set: `scripts/03_filter_rebalance.py::_pseudonyms()` replaces every name of `examples.private_names` wherever it stands. Measured on `data/processed_r2g_v3_1` (built before the fix): every folder after `Users/` is one of the four placeholder users, 0 private names. No drive-letter repository path is in that set either (0 hits). What that set does hold is 1,647 `/d/Github/<folder>` paths with 55 distinct folder names; those come from the Git-Bash form that the patterns did not know at all, which is the gap #98 was opened for, not this one.

So the measured effect of this gap is on the normalized file, not on a set that was trained on or uploaded: 25 repository paths in the first normalized file of this branch.

## Fix

`65d1b9c`: the three patterns are applied in a loop until a pass replaces nothing, so the path in the tail of a match is masked by the next pass (`redact_text()`). The user segment of the home-folder patterns no longer takes a `:`, so that a `PATH` splits at it. `POSIX_USER_PATH_RE` got the lookbehind `(?<!<WORKSPACE>)`: without it the second pass read the rest of an already masked `/home/alice/home/x` as another home path and wrote `<WORKSPACE><WORKSPACE>`.

`8babc56`: the separators of `WIN_USER_PATH_RE` and `GITHUB_REPO_PATH_RE` are `[\\/]+`, and `_norm_slashes()` turns any run of backslashes and slashes into one slash.

The loop was chosen over a narrower tail class. Taking `;`, `:`, `#` and `,` out of the tail would cut real paths (`C:` inside a longer text, a file name with a comma or a `#`), and the tail is shared by three patterns.

## How it was found

By scanning the normalized file for the shape that the masks are meant to remove, after the Git-Bash paths of #98 were done. The first scan gave 25 hits; all 25 were the second or a later path of a list. After `65d1b9c` the same scan gave 2, both sed commands with `\/`. After `8babc56` it gave 0.

A first guess, that these were paths inside JSON-escaped strings (`\\\\`), was wrong: `_PATH_TAIL` already handles runs of backslashes, and the hits had plain slashes.

## Why it slipped through

Test gap. Every path test in `tests/test_redact_normalize.py` gave `redact_text()` one path, or several separated by whitespace or quotes. No test had two paths with only a list separator between them, and the acceptance check of the normalized file counted hits, not leftovers.

The earlier post-mortem of the same file (`2026-12-26-redaction-after-word-boundary-escape.md`) ends with the action item to scan a normalized file for what the rules should have removed. That scan is what found this.

## Validation

- `test_every_path_of_a_list_of_paths_is_masked` (8 cases: `;`, `#`, `:`, PowerShell `;`, `,`, a folder named `home` inside a home path, a redirect `>/home/...`, sed-escaped separators). Seen red before each fix.
- The scan of `data/interim/full_normalized_v7_translated.jsonl` (all sources, 2026-12-26, code of `8babc56`): 0 drive-letter repository paths. Before: 25, then 2.
- `data/processed_r2g_v4` (built from that file with the code of `4e52695`): 0 repository paths of the drive form and 0 of the Git-Bash form (`v3.1`: 1,647), 0 private names, every folder after `Users/` one of the four placeholder users.
- Not checked: paths on other drive roots than `Users` and `Github`. The masks know only those two.

## Action items

- The leftover scan is not part of the suite or of `02`: it is a script outside the repository. To put it into `02` as a count in the manifest (`unmasked_paths`), so that a rerun shows the number without anyone asking — ledger row, no issue yet.
- `data/processed_r2g_v3_1` in the private Hugging Face repository holds the 55 repository folder names of the Git-Bash form. The developer decides whether that copy is replaced when `v4` is uploaded.
