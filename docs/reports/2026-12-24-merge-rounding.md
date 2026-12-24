# Post-mortem: nearest-step Q8_0 merge dropped the first trained adapter (#12)

**Summary.** Merging the first Round 1 LoRA adapter into `UD-Q4_K_XL` with the nearest-step Q8_0 quantizer kept only 8 to 36% of the trained change (median per matrix type). The Q8_0 base weights already sit on their quantization steps and the adapter change is about 0.2% of the weight norm, so rounding `old + delta` to the nearest step returned the old bytes for most elements. Fixed in `8ee54f5` (`feat/12-q4-training-probe`, issue #12) by stochastic rounding in `train/merge_lora_gguf.py:21` (`round_q8`); on the regression fixture the retained change went from 34.6% to 101.0%, and on the real adapter from 8–36% to 99–100%.

## Symptom

`merge()` reported very little of the trained adapter in the merged file. Per matrix type, the median retained fraction (`change_kept`) of the first trained adapter was 8 to 36%: the served file behaved like the base model even though the adapter had trained. The text output and tests of `merge_lora_gguf.py` were all green, because the existing test used an adapter whose change was larger than one rounding step.

## Root cause

`train/merge_lora_gguf.py::merge` computed the dense update

```python
delta = (alpha / a.shape[0]) * (b @ a)
t.data[...] = quantize(old + delta, t.tensor_type)   # before 8ee54f5
```

Q8_0 stores 32 values per block as int8 plus one fp16 step. The base GGUF was itself quantized to Q8_0, so after `dequantize(old)` every value lies exactly on a quantization step. For an element whose `delta` is smaller than half a step, `quantize(old + delta)` with round-to-nearest maps straight back to `old`, so the element's update is discarded. The first adapter's change is about 0.2% of the weight norm (`change_vs_weight` 0.00281 on the fixture; ~0.2% on the real adapter), which is below one step for most entries. Only elements where `delta` happened to cross a step, or where it changed a block's maximum (and so its step), survived — hence 8–36%, not zero.

The attention matrices in `UD-Q4_K_XL` are Q8_0; the base weights sit on the steps; the old merge treated `quantize()` as an accurate round-trip of a small change. It is not.

## Why it produced the symptom

Strata has no LoRA loader, so the merged GGUF is what gets served. A merge that keeps 8–36% of a change leaves the served model almost equal to the base. The bug therefore looks like "training did not work", while the adapter is fine and the loss is in the write-back. The original test `tests/test_merge_lora_gguf.py:50` (`test_merged_tensor_is_base_plus_scaled_adapter`) used an adapter with a large change and a tolerance of 0.1, so nearest rounding passed it; nothing tested a change smaller than the rounding step.

## How it was found

1. The merge report's `change_kept` on the first real adapter was far below 1 (8–36% medians by matrix type). That number is computed from the merged file, not from training logs.
2. Reading: Gupta et al. 2015 on stochastic rounding (unbiased in expectation), and LoTA-QAF on losing precision when high-precision adapters are folded into low-precision weights; both are recorded in `docs/research/references.md` under "Merging a small change into quantized weights".
3. Experiment: compared nearest rounding with stochastic rounding on the real adapter per matrix type (see Validation), and added a small-delta fixture to reproduce it deterministically.

## Fix

`8ee54f5` replaces the nearest-step write with `round_q8(x, old, rng)` (`train/merge_lora_gguf.py:21`):

- reads each block's fp16 step from the tensor's old bytes; if the new block maximum still fits `127 * step` the step is kept, otherwise it is recomputed as `max / 127`;
- scales the new values by that step and rounds each one up or down at random, with probability equal to its distance from the lower step: `floor(scaled + rng.random(...))`, clipped to `[-127, 127]`;
- uses a fixed generator, `np.random.default_rng(0)`, so the merged file and its report are deterministic.

`merge` (`train/merge_lora_gguf.py:37`) now accepts only Q8_0 tensors and raises `only Q8_0 tensors can be merged, the base has ...` for anything else, so a weight type that does not have this rounding cannot silently lose the update again. The report now carries `change_kept`, `rounding_vs_change` and `noise_on_adapter_inputs` (the rounding noise in the directions the adapter reads).

## Validation

Local, 2026-12-24, `python -m pytest -q tests/test_merge_lora_gguf.py tests/test_chat_mask.py` with the uv Python 3.12 that has `gguf` installed: **15 passed**. The two new tests in `8ee54f5` are `test_a_change_smaller_than_the_rounding_step_survives` (`tests/test_merge_lora_gguf.py:65`) and `test_a_weight_type_without_this_rounding_is_refused` (`tests/test_merge_lora_gguf.py:79`).

On the regression fixture (256×512 Q8_0 weights, adapter rank 2, `b` scaled by 0.002, alpha 2, seed 1) measured here:

| Merge | `change_kept` |
|---|---:|
| round to nearest step (old code) | 0.3461 |
| stochastic rounding (`merge()` now) | 1.0097 (`round_q8` report `change_kept`) |

`change_vs_weight` = 0.00281, `rounding_vs_change` = 1.944, `noise_on_adapter_inputs` = 0.1416 on that fixture: the retained change is unbiased, the price is rounding noise, not a lost update.

On the first real trained adapter (Round 1, recorded in `docs/research/references.md`): nearest-step kept 8–36% of the change (medians per matrix type); stochastic rounding keeps 99–100%, with rounding noise about 0.5% of the weights and about 0.23 of the change in the directions the adapter reads. Behaviour of the noise alone was measured on 52 replay points at temperature 0: 0 replies cut off by loops for the original model, **2 with rounding noise alone**, 7 with the two-epoch adapter at half strength, 16 at full strength; with the server's own sampling (temperature 1.0) the full-strength adapter had 0. That is the honest cost of the fix: at temperature 0 the rounding noise can produce loops, though fewer than the adapter itself, and none at the sampling used in real sessions. The Round 2 probe re-measures the merged model end to end.

Not re-run here: a fresh full training merge and GPU evaluation of Round 2 (it runs on Colab; this record covers the merge unit and the already-recorded Round 1 measurements).

## Why it slipped through

The merge test's adapter delta was above a Q8_0 step, and its tolerance was loose (0.1); the test checked that merging does something, not that a step-sized update survives. The first real adapter was the first workload with a change below one step, and the loss is silent: the file loads, every tensor checksum is valid, and the model answers. The measurement that caught it was `change_kept` from the merge report — not a unit test.

## Action items

- Keep `round_q8`, the small-delta regression test and the Q8_0-only guard; read `change_kept` from every merge report before evaluating a merged GGUF.
- If a larger quantizer coverage is ever needed (Q4_K, Q6_K), it needs its own stochastic write-back and its own small-delta test; the current guard refuses those types on purpose.
- Round 2's merged file must be evaluated on the eight criteria and the replay points with the server's sampling; noise at temperature 0 is already known and must not be mistaken for a training failure.
