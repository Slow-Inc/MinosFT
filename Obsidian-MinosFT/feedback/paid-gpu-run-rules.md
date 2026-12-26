---
name: paid-gpu-run-rules
description: Rules for a paid GPU run, from the mistakes of the Round 2g run (2026-12-26/27, #100) — a two-step probe measures compile and not speed; read a stack before changing anything; stop a process by its PID; probe on every new machine
type: feedback
---

# Rules for a paid GPU run

The developer asked on 2026-12-27 that the mistakes of the Round 2g run be written down as rules for the next rounds. Each rule names the mistake it comes from.

## 1. Never quote hours or cost from `--max-steps 2`
The first two steps of `train/run_lora.py` are `torch.compile` on one CPU thread, with the card at 0%. A two-step probe proves that the run fits, evaluates and exports. It says nothing about speed: its `seconds_per_token` was 0.00272 on an A40 and 0.00278 on an H100 NVL, the same on two cards that differ several times in compute. From step 3 the H100 NVL took 2 to 37 seconds a step.

**The mistake:** "12.4 hours and 7.6 USD on the A40" was given to the developer from that number, called measured, and the cards were compared against it. Credit was added on that comparison. The speed of the A40 was never measured.

**Do:** time steps 3 onward over 10 steps or more (`--max-steps 12`, or the first steps of the real run) and sample `nvidia-smi` utilization every 15 seconds from the start. Do not pass a two-step `report.json` to `--fit`. A number that goes into a decision is given with what it measured and over how many steps.

## 2. Nothing is changed on a paid machine from a guess
**The mistake:** the card was idle in step 1; the network volume was guessed to be slow, the weights were copied to `/dev/shm` and the probe was killed twice. The stack then showed `torch/_dynamo`: the compile that the A40's own `first_step_min` and a comment in `run_lora.py` already recorded. Cost: 8 minutes.

**Do:** compare with the same field of the previous `report.json` first. For a stack, py-spy is refused in the container (no `SYS_PTRACE`): start the script through a wrapper that calls `faulthandler.register(signal.SIGUSR1)` and then `runpy.run_path("train/run_lora.py", run_name="__main__")`, and send `kill -USR1 <pid>`. A running paid job is left alone until the stack is read.

## 3. Over SSH, stop a process by its PID
`ssh host 'pkill -f /workspace/probe.sh; ...'` kills its own shell, because the SSH command line holds the pattern, and the rest of the command never runs. Put the commands in a script file on the machine, or use the PID.

## 4. Probe again on every new machine
`train/setup_vm.sh` installs unsloth from the head of its repository, and the commits differed between two pods four hours apart. The probe is what shows that the stack still trains, evaluates and exports.
