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
- **What we did:** the reasoning slice comes from Qwen4 itself. It solves problems with computed answers, and only right answers are kept.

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
- **What we did:** round 1 uses a few hundred examples. More examples are the next step if behaviour moves in the right direction but not far enough.
