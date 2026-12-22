# Survey Manifest — Provenance Cache

> **What it's for:** so a later scan (a new report, an ADR, an audit) does **not** re-read
> files, issues, or PRs that haven't changed.

## Fragment index

| Fragment | Scope | Status |
|---|---|---|
| _(none yet — add one fragment file per area as surveys run)_ | — | — |

## Already surveyed — don't repeat unless diffing

_(empty — link back to canonical outputs such as ADRs, PRDs, or reports instead of duplicating findings)_

---

## Scan procedure (for the next agent)

1. Open the fragment covering the area to update (see the Fragment index above).
2. Before re-reading, check whether the recorded source changed:
   - Code/docs: `git log -1 --format=%H -- <path>` vs stored `last_commit` — equal ⇒ **skip**.
   - Issue/PR: `gh issue view <n> --json updatedAt` / `gh pr view <n> --json updatedAt` vs stored `updated_at` — equal ⇒ **skip**.
3. If changed, read only the diff (`git diff <last_commit>..HEAD -- <path>`), not the whole file, unless the diff is huge.
4. Update only the changed part and bump `last_commit` / `updated_at`.

## Per-entry schema

```markdown
### <file path>                         <!-- code/doc -->
- **last_commit:** <full SHA from `git log -1 --format=%H -- <path>`>
- **lines_covered:** <"1-450 (full)" | "230-310 (partial — boilerplate skipped)">
- **read_date:** 2026-12-22
- **findings:** <short bullets with line-number references>

### Issue/PR #<n>                        <!-- github -->
- **state:** open/closed/merged (at read time)
- **updated_at:** <ISO timestamp from gh>
- **read_date:** 2026-12-22
- **findings:** <short bullets>
```
