# Triage Labels

The skills speak in terms of five canonical triage roles. This file maps those roles to the actual label strings used in this repo's issue tracker (`Slow-Inc/MinosFT`).

| Label in mattpocock/skills | Label in our tracker | Meaning |
| --- | --- | --- |
| `needs-triage` | `needs-triage` | Maintainer needs to evaluate this issue |
| `needs-info` | `needs-info` | Waiting on reporter for more information |
| `ready-for-agent` | `ready-for-agent` | Fully specified, ready for an AFK agent |
| `ready-for-human` | `ready-for-human` | Requires human implementation |
| `wontfix` | `wontfix` | Will not be actioned |

When a skill mentions a role (e.g. "apply the AFK-ready triage label"), use the corresponding label string from this table.

## T4 delta — additional label groups

- **Component** — one per issue (which part of MinosFT owns it): `data-pipeline`, `training`, `eval`, `infra`.
- **Type** — one or more: `Bug`, `tech-debt`, `security`, `Optimization`, `Cleanup`, `Feature`, `Test`.
- **Severity** — one per Bug/Security: `critical`, `Major`, `Minor`.
- **Lifecycle** — `Latent` (exists in code, not yet manifested), `Dormant` (real but deprioritised).

> **Note on `Bug` vs default GitHub `bug`:** GitHub treats label names case-insensitively for uniqueness, so if the default lowercase `bug` label already exists on the repo it satisfies the `Bug` slot unless renamed.

## Conventions

- Every issue has ≥1 triage-state label and exactly one component label (`data-pipeline`, `training`, `eval`, or `infra`).
- **`security` issues must carry `critical` or `Major`** — a `Minor` security label is not valid.
- A `Latent` bug that activates is upgraded to a full `Bug` issue with severity.
- Keep this table in sync with live GitHub labels (`gh label create --repo Slow-Inc/MinosFT ...`).
