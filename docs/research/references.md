# Research log

Every paper or article that a MinosFT decision relies on is listed here, in the change that uses it. "Read" says how much of the source was read. A finding from a different model or task is a reason to try something, not proof that it works here.

## Used in round 1 (2026-12-23)

### Train on repairs, not on failed actions
- **Kai Ouyang, Dongyang Hou, et al., "RS-Claw-Evolution: Environment-Feedback-Driven Evolution for Lightweight Remote Sensing Agents in Long-Horizon Tasks", 2026.** [arXiv:2609.22258](https://arxiv.org/abs/2609.22258)
  - Found: masking the loss on erroneous turns lowered the paper's EIR metric from 36.9 to 31.6 (Qwen3-4B) and from 23.7 to 18.0 (Qwen3-8B), with accuracy 37.5 to 41.5 and 44.9 to 46.6.
  - Read: HTML version, through a summary. Check Table II before quoting it. The definition of EIR was not read.
- **Chengqi Duan, Zhekai Chen, et al., "VideoPkg: Bringing Code-as-Action to Small Video Agents", 2026.** [arXiv:2612.06392](https://arxiv.org/abs/2612.06392)
  - Found (Table 3, 2,000 trajectories, Qwen3-VL-2B, full fine-tuning): training on failed calls gave 44.1% accuracy and 9.2% errors. Deleting them gave 34.2% and 7.9%. Keeping them in context without loss gave 45.3% and 3.11%.
  - Read: HTML version.
- **Yihan Chen, Benfeng Xu, et al., "Training LLM-Based Agents with Synthetic Self-Reflected Trajectories and Partial Masking", 2025.** [arXiv:2505.20023](https://arxiv.org/abs/2505.20023)
  - Found (Table 3, LLaMA2-7B-Chat): partial masking raised the average reward only from 0.665 to 0.672, and one of five columns was better without it (0.816 against 0.716).
  - Read: HTML version.
- **What we did:** a call whose result reports a failure stays in the example as context but gets no loss. The repair that follows is trained (`scripts/03_filter_rebalance.py`).

### Keep the model's own way of reasoning
- **Zhaorui Yang, Tianyu Pang, et al., "Self-Distillation Bridges Distribution Gap in Language Model Fine-Tuning", ACL 2024.** [arXiv:2402.13669](https://arxiv.org/abs/2402.13669)
  - Found (Llama-2-7b-chat, mostly LoRA): after fine-tuning on another task, GSM8K fell from 29.4 to 21.5 with the usual targets, and stayed at 29.1 when the model rewrote the targets itself. The same pattern held for HumanEval (13.4, 9.8, 15.2).
  - Read: abstract and HTML version, partly through a summary.
- **AWS, "Exploring self-distilled reasoning for supervised fine-tuning with Amazon Nova".** [Article](https://aws.amazon.com/blogs/machine-learning/exploring-self-distilled-reasoning-for-supervised-fine-tuning-with-amazon-nova/)
  - Found: a search summary says that adding the model's own reasoning traces keeps reasoning ability better.
  - Read: **not read.** The page returned only navigation text, so no number from it is used.
- **What we did (round 1; since 2026-12-25 the anchors are answers by Opus 5.6):** the reasoning slice comes from Qwen4 itself. It solves problems with computed answers, and only right answers are kept.

### LoRA settings
- **John Schulman and Thinking Machines Lab, "LoRA Without Regret", 2025.** [Article](https://thinkingmachines.ai/blog/lora/)
  - Found: the best LoRA learning rate is about 10 times the full fine-tuning rate. LoRA tolerates large batches less. **Attention-only LoRA does clearly worse than LoRA on the MLP layers**, also on a mixture-of-experts model.
  - Read: full text.
- **What we did:** small batches. **We depart from the layer advice:** the expert layers stay frozen, because they are stored at 4 to 6 bits and Strata's merged file keeps those types. If round 1 learns too little, this is the first setting to question.

### Which quantization to train on
- **Yoshiki Kubota, Hirotada Honda, et al., "Cross-Version Δ-Transfer of QLoRA-Trained Adapters", EMNLP 2026.** [Paper](https://aclanthology.org/2026.emnlp-main.1332.pdf)
  - Found: adapters trained on a 4-bit (NF4) base and then used on a 16-bit base of the next model version score close to adapters trained in 16-bit: the gap is at most 0.02 on 54 of 60 settings (Llama 3, Mistral, Qwen2; 7-8B). The same 4-bit-trained adapter served on a 4-bit base instead of a 16-bit one stays within 0.02 on 53 of 60. One multiple-choice task (CommonsenseQA) lost clearly.
  - Read: abstract, sections 1 and 5, Table 5, Appendix D and E in part.
  - Limits: NF4 and 16-bit only, no GGUF types, no mixture-of-experts model, no tool-use task.
- **Benjamin Marie, "Training, Loading, and Merging QDoRA, QLoRA, and LoftQ Adapters", 2024.** [Article](https://kaitchup.substack.com/p/training-loading-and-merging-qdora)
  - Found (Mistral 7B): merging the adapter into the unquantized model keeps the perplexity. Quantizing again after the merge costs quality, and how much depends on the quantizer: NF4 clearly worse, AWQ only slightly.
  - Read: through a summary. The values are in images and were not read.
- **Unsloth, "Qwen4" model documentation, section on the Engram table, 2026.** [Documentation](https://unsloth.ai/docs/models/qwen4), and `engram/README.md` of the [model repository](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF)
  - Found: the n-gram table (`per_layer_token_embd.weight`, 128 × 160,003,584 values) is a file of its own, and any quant can be paired with a table of another precision. Relative RMSE against BF16: Q8_0 0.0053, Q5_1 0.0377, IQ4_NL 0.0758. Mean KLD with `UD-Q4_K_XL`: BF16 0.0352, Q8_0 0.0352, Q5_1 0.0358, IQ4_NL 0.0375, so a Q8_0 table lowers it by about 6% and BF16 adds nothing. For inference the table is kept in system RAM or read from disk.
  - Read: `engram/README.md` verbatim (sizes, RMSE, the two ways to swap a table). The KLD figures are from the documentation page through a summary.
  - Limits: KLD and RMSE, not a task score by table precision; inference only, nothing on training from the GGUF.
- **What we did (2026-12-26, #92):** the developer decided that the table is used at Q8_0 in training, the probe and the evaluation.
- **What we did:** round 1 trains on `UD-Q4_K_XL`, the file that is served. The adapter is also exported unmerged, so it can be merged into another quantization of the same model. Every such merge needs its own evaluation.

### Merging a small change into quantized weights
- **Suyog Gupta, Ankur Agrawal, et al., "Deep Learning with Limited Numerical Precision", ICML 2015.** [arXiv:1502.02551](https://arxiv.org/abs/1502.02551)
  - Found: stochastic rounding (up or down at random, with odds set by the distance to each step) has an expected rounding error of zero. Networks trained with 16-bit fixed-point numbers lose little or no accuracy with it.
  - Read: abstract and a search summary. The paper is about training, not about merging adapters.
- **"LoTA-QAF: Lossless Ternary Adaptation for Quantization-Aware Fine-Tuning", 2025.** [arXiv:2505.18724](https://arxiv.org/abs/2505.18724)
  - Found: merging high-precision adapter weights into low-precision weights can lose accuracy, because they get truncated. It trains ternary adapters that fit the quantized steps instead.
  - Read: search summary only.
- **What we did:** measured it. The attention matrices in `UD-Q4_K_XL` are Q8_0. Rounding to the nearest step kept only 8 to 36% (medians per matrix type) of the first trained adapter, because the old weights sit exactly on the steps and the change is only about 0.2% of the weights. Stochastic rounding keeps 99 to 100% of it. The price is random noise of about 0.5% of the weights, and about 0.23 of the change in the directions the adapter reads.

### Why round 1 looped, and what round 2 changes
- **Qwen team, "Quickstart" (Qwen3 documentation).** [Page](https://qwen.readthedocs.io/en/latest/_sources/getting_started/quickstart.md.txt)
  - Found: in thinking mode, do not use greedy decoding. It can lead to worse answers and endless repetitions.
  - Read: search summary only. It is about Qwen3, not Qwen4.
- **"Wait, Wait, Wait... Why Do Reasoning Models Loop?", 2025.** [arXiv:2512.12895](https://arxiv.org/abs/2512.12895)
  - Found: a mismatch between the training distribution and the learned model is a key cause of loops.
  - Read: search summary only.
- **Li et al., "Repetition In Repetition Out: Towards Understanding Neural Text Degeneration from the Data Perspective", NeurIPS 2023.** [arXiv:2310.10226](https://arxiv.org/abs/2310.10226)
  - Found: repetition in the training text and in the generated text are strongly correlated.
  - Read: search summary only. **It does not explain our case:** of the 1,298 thinking texts that round 1 trained on, 1 repeats more than 5% of its 8-word sequences.
- **Yang et al., "Self-Distillation Bridges Distribution Gap in Language Model Fine-Tuning", ACL 2024.** [arXiv:2402.13669](https://arxiv.org/abs/2402.13669)
  - Found: letting the model rewrite the training answers in its own words reduces forgetting, and the task results stay as good or get better.
  - Read: search summary only. Not used in round 2. It is the next option if both arms of round 2 fail.
- **"A Pinch of SFT, A Dash of RL: When Reinforcement Learning Helps Long-Horizon Advertising Agents", 2026.** [arXiv:2609.22194](https://arxiv.org/abs/2609.22194)
  - Found: it normalizes the loss by the number of trained tokens, so that long trajectories do not dominate the gradient.
  - Read: search summary only.
- **What we measured:** on 52 replay points at temperature 0, replies cut off by loops were 0 for the original model, 2 with rounding noise alone, 7 with the two-epoch adapter at half strength, and 16 at full strength. With the server's own sampling (temperature 1.0) the full-strength adapter had 0. So the adapter makes greedy loops likely, and real use hides them.
- **What we did:** round 2 has more Claude turns, and it teaches a long turn by its first 384 tokens and its last 16. In round 1 long tool arguments were 44% of the trained characters. It runs as two arms that differ in one point: whether Gemini's thinking is taught or is only context. That the data mix causes the loops is a hypothesis, and the two arms test part of it.

### How much data
- **Jiayi Pan, Xingyao Wang, et al., "Training Software Engineering Agents and Verifiers with SWE-Gym", ICML 2025.** [arXiv:2412.21139](https://arxiv.org/abs/2412.21139)
  - Found: 491 successful trajectories raised Qwen2.5-Coder-32B from 7.0 to 20.6 on SWE-Bench Verified, with full fine-tuning for up to 5 epochs.
  - Read: abstract and HTML version, partly through a summary.
- **Yunze Han, "A Systematic Evaluation of Trajectory Data Curation for LoRA Fine-Tuning of Code Agents", 2026.** [arXiv:2607.17205](https://arxiv.org/abs/2607.17205)
  - Found: going from 500 to 1,000 examples cut the cross-entropy loss by about 12.7%, while quality filtering changed it by less than 1% at that size and by 3.6% at 2,000.
  - Read: abstract only.
- **What we did (round 1; for Round 2g v2 see the section below):** round 1 uses a few hundred examples. More examples are the next step if behaviour moves in the right direction but not far enough.

## Read for the Round 2g v2 proportions (2026-12-26)

Question: how much tool-use data, how concentrated, and mixed with how much other data. None of these papers trains a 35B mixture-of-experts model with a rank-16 QLoRA; all but three use full fine-tuning. They bound the answer; they do not give it.

### How many trajectories
- **John Yang, Kilian Lieret, et al., "SWE-smith: Scaling Data for Software Engineering Agents", 2025.** [arXiv:2504.21798](https://arxiv.org/abs/2504.21798)
  - Found: 5,016 resolved trajectories (about 58 turns each, context 32,768) take Qwen2.5-Coder-32B to 40.2% on SWE-bench Verified; 500 give 28.2%. Full fine-tuning, learning rate 5e-5, at most 3 epochs. At 700 trajectories the score grows about logarithmically with the number of repositories (4, 25, 50, 100). No task instance is used more than 3 times, because easy tasks that are solved again and again lower the result. Task difficulty did not predict usefulness for training.
  - Read: HTML v2, sections 4 and 4.1 verbatim; appendix F through a summary. The per-point values of the scaling figures were not readable.
- **Ethan Shen, Daniel Tormoen, et al., "SERA: Soft-Verified Efficient Repository Agents", ICML 2026.** [arXiv:2601.20789](https://arxiv.org/abs/2601.20789)
  - Found: resolve rate by number of training samples: 400 → 33.5%, 750 → 36.4%, 1,500 → 38.9%, 3,000 → 39.7%, 4,200 → 41.8%, 7,400 → 44.0%, 16,000 → 46.6%. The authors fit a power law and name no size where the gain stops. 8,000 trajectories of one repository match the teacher on that repository. Full fine-tuning, 3 epochs, learning rate 1e-5, context 32,768. About a quarter of trajectories exceed 32K; cutting them in order (43.0%) beats using only those that fit (40.6%) and random cutting (37.5%).
  - Read: HTML v2, section 3.2 and figure captions verbatim; the tables through a summary.
- **Jiayi Pan, Xingyao Wang, et al., "Training Software Engineering Agents and Verifiers with SWE-Gym", ICML 2025.** [arXiv:2412.21139](https://arxiv.org/abs/2412.21139) (also above)
  - Found: "no signs of saturation at 491 trajectories". A successful trajectory is about 19 turns and 19,000 tokens. At most 2 trajectories per task instance: on the 7B model, cap 1 gives 9.0%, cap 2 9.7%, cap 3 7.7%, no cap 9.3% (zero-shot 7.0%).
  - Read: HTML, sections 4.2 and 4.3 verbatim; the cap table through a summary.
- **Chunting Zhou, Pengfei Liu, et al., "LIMA: Less Is More for Alignment", NeurIPS 2023.** [arXiv:2305.11206](https://arxiv.org/abs/2305.11206)
  - Found: 1,000 curated examples align a 65B model; more examples without more diversity of prompts give sharply diminishing returns, better quality gives large gains.
  - Read: search summary of the abstract and ablations only.
- **Dan Biderman, Jacob Portes, et al., "LoRA Learns Less and Forgets Less", 2024.** [arXiv:2405.09673](https://arxiv.org/abs/2405.09673)
  - Found: on code, LoRA learns clearly less than full fine-tuning and keeps more of what the base model could do; it is more sensitive to learning rate, target modules and rank.
  - Read: search summary only.

### How much other data beside the trajectories
- **Aohan Zeng, Mingdao Liu, et al., "AgentTuning: Enabling Generalized Agent Abilities for LLMs", 2023.** [arXiv:2310.12823](https://arxiv.org/abs/2310.12823)
  - Found: 1,866 trajectories mixed with general chat data. The share of agent data was scanned from 0 to 1 in steps of 0.1 on the 7B model; 0.2 was best on held-out tasks. At 0.2: held-in 0.19 → 1.96, held-out 0.38 → 0.67, general 0.63 → 0.62. The scores of the other shares are not given.
  - Read: HTML, sections 2.1.3 and 2.2.2 and table 4 verbatim.
- **Yifan Song, Weimin Xiong, et al., "AgentBank: Towards Generalized LLM Agents via Fine-Tuning on 50000+ Interaction Trajectories", 2024.** [arXiv:2410.07706](https://arxiv.org/abs/2410.07706)
  - Found: trained on 80% trajectories, 10% general chat, 10% code. Without the general data MMLU falls from 47.7 to 23.1; with a growing general share the held-out agent score falls.
  - Read: HTML, the training setup verbatim; the ablations through a summary.
- **Zehui Chen, Kuikun Liu, et al., "Agent-FLAN: Designing Data and Methods of Effective Agent Tuning for Large Language Models", 2024.** [arXiv:2403.12881](https://arxiv.org/abs/2403.12881)
  - Found: agent data and chat data at 1:1. With 25 / 50 / 75 / 100% of the data the gain is largest at 25% and slower after it. General scores stay level.
  - Read: HTML v1, section 5 verbatim; the appendix through a summary.

### How many examples without thinking
- **"Demystifying Hybrid Thinking: Can LLMs Truly Switch Between Think and No-Think?", 2025.** [arXiv:2510.12680](https://arxiv.org/abs/2510.12680)
  - Found: on Qwen2.5-7B with 80k samples, thinking accuracy on MATH500 is 85.9 at one thinking sample per no-think sample, 84.7 at 1:2 and 83.1 at 1:4 (AIME24: 27.7, 25.0, 20.6). More no-think data lowers the thinking mode.
  - Read: HTML v1 through section 4.2, verbatim.
- **"Reasoning-Trace Collapse: Evaluating the Loss of Explicit Reasoning During Fine-Tuning", 2026.** [arXiv:2605.21127](https://arxiv.org/abs/2605.21127)
  - Found: a LoRA (3 epochs, learning rate 1e-5) on examples that all lack thinking takes Qwen3-8B to 0% valid reasoning on the evaluation task. Taking the empty thinking block out of the loss keeps most of it. The share of examples without thinking is never varied.
  - Read: HTML through section 5.3 verbatim; table 3 through a summary.

- **What we did:** measured `data/processed_r2g_v2` (built 2026-12-26) in the same units. 1,762 tool-use examples of about 24,900 tokens each, from 321 sessions; 7 sessions hold 45% of the tokens and 93 sessions with more than 3 examples hold 1,414 of the 1,762. 40% of the examples are prose or short answers (1.2% of the tokens). 14.2% of the taught turns have no thinking. The count is on the rising part of every curve above; the concentration is what the papers warn against. **After #80 (same day):** 774 tool-use examples of about 23,400 tokens each from 273 sessions, at most 10 per session; the seven largest sessions hold 11% of the tokens; every taught turn of a tool-use example has thinking. 1,939 examples and 18.6M tokens in all.

## Choosing the card for the Round 2g run (2026-12-27)

### Is this fine-tuning bound by compute or by memory bandwidth
- **Yuchen Xia, Jiho Kim, et al., "Understanding the Performance and Estimating the Cost of LLM Fine-Tuning", 2024.** [arXiv:2408.04693](https://arxiv.org/abs/2408.04693)
  - Found: QLoRA of Mixtral-8x7B (a mixture of experts) on one A40 of 48 GB, at 128 tokens a sequence. The MoE layer takes 85% of the time and matrix multiplication is the largest part of it. The memory-bandwidth use of the matmul kernels falls as the batch grows, because the weights are loaded once for the whole batch, while that of de-quantization does not depend on the batch; "As the batch size increases, LLM fine-tuning transitions from being memory-bound to compute-bound" (Takeaway 5). Table IV, from the paper's model and not measured end to end: A40 48 GB, batch 4, 1.01 queries a second; A100 80 GB, batch 17, 2.74; H100 80 GB, batch 17, 4.90.
  - Read: the PDF's text, sections III to V-C, verbatim for the lines above. The figures were not read.
- **Max Shad, Yasin Mazloumi, "Which Kempner Partition Should Your Job Run On?", Kempner Institute handbook, 2026.** [page](https://handbook.eng.kempnerinstitute.harvard.edu/technical_blog/choosing_gpu_partition.html)
  - Found (measured, one GPU, PyTorch 2.8, a 0.94B decoder in bf16, 12 sequences of 1,024 tokens): training at 30,191 tokens a second on an A100 40 GB and 73,899 on an H100 80 GB, 2.45 times. BF16 matmul 267 and 710 TFLOPS; a device copy 1,384 and 3,042 GB/s. The page calls the training step "partly memory bound".
  - Read: through a summary of the whole page. No A40, RTX A6000, L40 or L40S is on it.
- **Lambda, "RTX A6000 Deep Learning Benchmarks", 2021.** [page](https://lambda.ai/blog/nvidia-rtx-a6000-benchmarks)
  - Found: an A100 trains convolutional networks 58 to 92% faster than an RTX A6000, the workstation card of the A40's chip. TF32, an old software stack.
  - Read: a search summary only.
- **NVIDIA datasheets, memory bandwidth:** A40 696 GB/s, A100 80 GB 2,039 (PCIe 1,935), H100 SXM 3,350, H100 PCIe 2,000, H100 NVL 3,900 (one older datasheet defines that figure for a pair of cards). Read: search summaries of the datasheets and product pages.

- **What we did:** measured our own run on an A40 (0.00272 s a token at 32,768 tokens a sequence, `docs/reports/2026-12-26-probe-stack-and-collator.md`). One sequence of ours holds more tokens than a whole batch of either source, so by Takeaway 5 the matmuls are on the compute-bound side; that is a reading of the paper and was not profiled here. The ratios above put an A100 80 GB at 1.6 to 2.7 times the A40 and an H100 at 3 to 4.9 times: a range from other models and shorter sequences, and no measurement of ours on either card.
- **What the run showed (2026-12-27):** the 0.00272 s above was the time of a step that still compiled, so the comparison against it does not hold, and the speed of the A40 was never measured (#106). The run was done on an H100 NVL: 0.00037 s a token, the card at 90% or more in 76% of the one-a-minute samples and its memory controller at 22.6% on average (`docs/reports/2026-12-27-round-2g-run-h100-nvl.md`). That agrees with the reading that the work is bound by compute on that card.

## Qwen4-35B-A3B Architecture, Failure Modes & Fine-Tuning Traps (2026-12-28)

Consolidated project knowledge reference: [qwen4-35b-a3b-architecture-and-finetuning-notes.md](qwen4-35b-a3b-architecture-and-finetuning-notes.md). Evidence check and corrections (2026-12-28): [2026-12-28-qwen4-efficient-behavior-evidence.md](2026-12-28-qwen4-efficient-behavior-evidence.md).

Key actionable references incorporated into `MinosFT v5`:
- **Qwen4 Hybrid Architecture (`3:1` Gated DeltaNet + QSA `2,048`-tok budget, 256 experts / 3B active, 20.48B layer-2 n-gram, 27-layer ViT, 56.82B stored, 1,048,576 context):** [Qwen/Qwen4-35B-A3B model card](https://huggingface.co/Qwen/Qwen4-35B-A3B) and repo `config.json`. `arXiv:2608.30320` is the **Qwen3.8-Next (125B/6B + 51B n-gram) design paper**, not a Qwen4-35B paper; cite it only for architecture lineage. `2B MTP` counts the borrowed embedding+output head; the standalone `mtp.*` weights are ~0.86B.
- **Empty `</think>` Skip Cascade (verified, vLLM #72149):** with empty prior reasoning blocks, next-step P(`</think>`) rose in 6 of 8 comparisons: low 36.0–76.8% → 50.5–89.9%, high 16.9–29.6% → 33.1–59.4%; `high` + `preserve_thinking=true` kept reasoning stable. The 0.04% single-turn high baseline is not the with-reasoning comparator; "doom spiral", "hmm - hmm", and "I'll stop thinking now and do it" are community observations/short-hand, not in #72149, and `tool_choice="required"` is a llama.cpp comment there. [vLLM #72149](https://github.com/vllm-project/vllm/issues/72149)
- **Thai Hanzi Leakage (30.3/41.2/58.6% foreign-script answers; English insertion 39.1/57.1/79.1%):** [iApp OpenThai 2.2](https://iapp.co.th/blog/openthai2p2-qwen4-35b-a3b). The output.weight row norms (0.42–0.64 for ~1,730 Thai tokens) and `(` projection drop (0.9835→0.3351, −65.9%) are from a secondary summary of a [Centillex report](https://medium.com/@RikuAlice/decoding-the-qwen4-mystery-why-do-chinese-characters-suddenly-appear-mid-sentence-in-thai-212ff8752d6e) (primary not retrieved; treat as single-secondary-source); [llama.cpp #34036](https://github.com/ggml-org/llama.cpp/discussions/34036) is a 15-language leak benchmark (`presence_penalty=1.5` worsens leaks), not Thai-specific; [Patronus](https://www.patronus.ai/blog/language-steering-weight-editing) reports Japanese (Chinese 58.3→5.0%, English 68.7→9.2%), not Thai.
- **Merge cliff & Joint Vision SFT ([HF #175](https://huggingface.co/Qwen/Qwen4-35B-A3B/discussions/175)):** two stacked effects (NF4 QLoRA quant→dequant + BF16 ULP rounding) lost 75.9% (DPO) / 86.1% (310 dense GRPO linears) of ΔW; Joint Vision SFT degraded MMLU-Pro −14% and was rescued by Split-Tower Merging (the short-caption cause is not in the post; the same post reports loops 19→22 after merge).
- **256-Expert BF16 Router Tie (`32.29%` overall, `43.75%` Layer 39 → FP32 router fix):** [HF Discussion #169](https://huggingface.co/Qwen/Qwen4-35B-A3B/discussions/169).
- **Target Modules (QSA + GDN), 4-bit Skip Scope, & MTP Head Re-Alignment (`0.511 → 0.753`, `+24.4%` decode):** [Unsloth Qwen4 Train](https://unsloth.ai/docs/models/qwen4/train), [wolfiesch/omp-lora](https://github.com/wolfiesch/omp-lora).
- **SAD Segment Weighting (`[REASON]` vs `[ACT]` gradient balance):** [arXiv:2505.13820](https://arxiv.org/abs/2505.13820).

## Qwen4 efficient-behavior evidence check (2026-12-28)

Claim-by-claim verdicts, exact quotes and access dates: [2026-12-28-qwen4-efficient-behavior-evidence.md](2026-12-28-qwen4-efficient-behavior-evidence.md). Where this section conflicts with the older Qwen4 notes above, the evidence note wins. New sources used for the v5 dataset policy:

- **Empty-think skip, loops, tool-call parsing:** [vLLM #72149](https://github.com/vllm-project/vllm/issues/72149), [HF Discussion #179](https://huggingface.co/Qwen/Qwen4-35B-A3B/discussions/179), [HF Discussion #132](https://huggingface.co/Qwen/Qwen4-35B-A3B/discussions/132), [basalt #1795](https://github.com/jesdga95/basalt/issues/1795), [basalt #3174](https://github.com/jesdga95/basalt/issues/3174), [gufo #1678](https://github.com/gufo-org/gufo/issues/1678), [llama.cpp #34036](https://github.com/ggml-org/llama.cpp/discussions/34036).
- **Efficient reasoning / overthinking:** [The Danger of Overthinking (arXiv:2502.08235)](https://arxiv.org/abs/2502.08235), [Stop Overthinking survey (arXiv:2503.16419)](https://arxiv.org/abs/2503.16419), [LiteCoT (arXiv:2505.19716)](https://arxiv.org/abs/2505.19716), [The Art of Efficient Reasoning (arXiv:2602.20945)](https://arxiv.org/abs/2602.20945), [Hybrid Thinking (arXiv:2510.12680)](https://arxiv.org/abs/2510.12680), [Reasoning-Effort Training (arXiv:2611.32131)](https://arxiv.org/abs/2611.32131), [Circular Reasoning (arXiv:2601.05693)](https://arxiv.org/abs/2601.05693), [Reasoning-Trace Collapse (arXiv:2605.21127)](https://arxiv.org/abs/2605.21127).
- **Qwen4 concise/Thai fine-tuning side effects:** [dymoo concise LoRA (premature `</think>` clipping)](https://huggingface.co/dymoo/Qwen4-35B-A3B-Pi-Hermes-Concise-LoRA), [iApp OpenThai 2.2.1 (leaks reduced, loop/non-Chinese compliance regression)](https://huggingface.co/iapp/OpenThai2.2-Qwen4-35b-a3b).

## Qwen4 benchmark-profile evidence (2026-12-30)

Verified snapshot, provenance and policy use: [2026-12-30-behavior-bottleneck-benchmark-evidence.md](2026-12-30-behavior-bottleneck-benchmark-evidence.md). Sources consulted 2026-12-30:

- **GPQA (reasoning guardrail):** David Rein, Betty Li Hou, Asa Cooper Stickland, Jackson Petty, Richard Yuanzhe Pang, Julien Dirani, Julian Michael, Samuel R. Bowman, "GPQA: A Graduate-Level Google-Proof Q&A Benchmark", 2023. [arXiv:2311.12022](https://arxiv.org/abs/2311.12022). 546 released multiple-choice questions (448 main; 198 Diamond); experts about 65% on the extended set / 81% on Diamond vs highly skilled non-experts with unrestricted web access about 34% / 22%, despite averaging 37 minutes per question. GPT-4 with search 39.4/41.0/38.8 across extended/main/Diamond vs closed-book 38.7/39.7/38.8 (search barely moved it). Fixed public set since 2023; contamination and small-size caveats. Read: abstract, introduction, §§2.1–2.3, §4 and Tables 2/5 (HTML extract).
- **Benchmark pages:** [Qwen4-35B-A3B model card](https://huggingface.co/Qwen/Qwen4-35B-A3B) (DeepSWE 61.8, NL2Repo 51.7; HF long-horizon/vision/3D claims; token-efficiency claim vs warning about low-effort retries), [Artificial Analysis model page](https://artificialanalysis.ai/models/qwen4-35b-a3b) (xhigh: index 24, 278k output/tokens-task, 49.6 min/task, MMMU-Pro 76.3), [FrontierCode-AA 2.0](https://artificialanalysis.ai/evaluations/frontiercode-2-0) (16.1% vs top ~54%), [Terminal-Bench 4.1](https://artificialanalysis.ai/evaluations/terminalbench-4-1) (21.7% AA vs 21.2 vendor snapshot; top 73.7%), [SWE-rebench](https://swe-rebench.com/) (29.7% resolved, pass@3 49.0%, 29.9M tokens/problem), [LiveBench 2.0](https://livebench.ai/) (Agentic 24.7, Coding 53.1, Reasoning 75.8, Research 77.5; Coding 77.8 in a supplied summary is not on the official page). AA reports neither GPQA nor HumanEval for this model; HumanEval 94.51 remains attribution-disputed.
