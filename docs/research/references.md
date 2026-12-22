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

### How much data
- **Jiayi Pan, Xingyao Wang, et al., "Training Software Engineering Agents and Verifiers with SWE-Gym", ICML 2025.** [arXiv:2412.21139](https://arxiv.org/abs/2412.21139)
  - Found: 491 successful trajectories raised Qwen2.5-Coder-32B from 7.0 to 20.6 on SWE-Bench Verified, with full fine-tuning for up to 5 epochs.
  - Read: abstract and HTML version, partly through a summary.
- **Yunze Han, "A Systematic Evaluation of Trajectory Data Curation for LoRA Fine-Tuning of Code Agents", 2026.** [arXiv:2607.17205](https://arxiv.org/abs/2607.17205)
  - Found: going from 500 to 1,000 examples cut the cross-entropy loss by about 12.7%, while quality filtering changed it by less than 1% at that size and by 3.6% at 2,000.
  - Read: abstract only.
- **What we did:** round 1 uses a few hundred examples. More examples are the next step if behaviour moves in the right direction but not far enough.
