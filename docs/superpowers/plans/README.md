# docs/superpowers/plans — index & status

Implementation plans produced before executing multi-step changes. Status: `LIVING` = active plan · `REALIZED` = work landed · `SNAPSHOT` = point-in-time · `ARCHIVED` = superseded · `TEMPLATE`.

> **Start here:** Check `../specs/README.md` for the corresponding design spec and `../../OPEN-WORK-LEDGER.md` for open work.

| File | Status | What it planned |
|------|--------|-----------------|
| [2026-12-28-v5.1-opus55-long-horizon-backfill-draft.md](2026-12-28-v5.1-opus55-long-horizon-backfill-draft.md) | `LIVING` | Integrated into `v5` Stage 2 batch: Hybrid `train=false` prefix + selective STaR action-grounded thinking backfill (`654` queued turns of `13` sessions, from `extract_stats.json` of the run: `97` surgical `Edit`, `187` recovery, `0` Thai) from `claude-opus-5-5` long-horizon coding sessions, merged with `v5` (`4,028` -> `4,682` total) for one single Colab A100 Stage 2 run |
| [2026-12-27-v5-guided-self-distillation-plan.md](2026-12-27-v5-guided-self-distillation-plan.md) | `LIVING` | Round 2g `v5` Teacher-Guided Self-Distillation pipeline: fix `.`-terminated progress lines, Stage 1 Teacher rationale + `key_points[]`, Stage 2 Base `Qwen4-35B-A3B` causal multimodal rewrite, Stage 3 deterministic + 0–10 rubric judge with retry, Score-Weighted SFT & harvested on-policy DPO/RPO pairs |
| [2026-12-22-minosft-master-plan.md](2026-12-22-minosft-master-plan.md) | `ARCHIVED` (2026-12-26: superseded by `../../OPEN-WORK-LEDGER.md`, README §6 and the amendments of ADR 0001) | End-to-end MinosFT execution plan: Phase A (5-part data curation & CJK filter), Phase B (dual-GPU QLoRA/optional DPO-ORPO), Phase C (5-axis eval suite), Phase D (issues `#2`–`#6`) |
