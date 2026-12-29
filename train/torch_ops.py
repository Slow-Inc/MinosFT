"""The parts of train/run_lora.py that need torch and no model, so that they are tested without a card (#110)."""
from __future__ import annotations

import torch
import torch.nn.functional as F


def weighted_token_loss(logits: torch.Tensor, labels: torch.Tensor, weights: torch.Tensor, items=None, chunk: int = 1024,
                        ignore: int = -100) -> torch.Tensor:
    """Cross entropy of the labelled positions, each times its weight, over `items` tokens.

    `items` is what the trainer counted in the accumulated group (`num_items_in_batch`); None divides by the labelled tokens
    of this batch. Either way equal weights give the loss of the default path, so the weights are the only change.
    Only labelled rows are raised to float32, `chunk` at a time: the full logits of a 32,768-token example are 30 GiB in
    float32. The model still builds the full logits, and the float32 rows stay in the graph until the backward pass,
    so this path needs more memory than the default one; how much on a card is not measured (#110).
    """
    targets = labels[..., 1:].reshape(-1)
    taught = (targets != ignore).nonzero(as_tuple=True)[0]
    rows = logits[..., :-1, :].reshape(-1, logits.size(-1))[taught]
    targets, scale = targets[taught].to(rows.device), weights[..., 1:].reshape(-1)[taught].to(rows.device, torch.float32)
    total = torch.zeros((), dtype=torch.float32, device=rows.device)
    for start in range(0, len(taught), chunk):
        part = slice(start, start + chunk)
        total = total + (F.cross_entropy(rows[part].float(), targets[part], reduction="none") * scale[part]).sum()
    if items is None:
        return total / max(len(taught), 1)
    return total / (items.to(total.device) if torch.is_tensor(items) else items)


def plain_linears(model: torch.nn.Module, suffix: str) -> list[tuple[str, torch.nn.Linear]]:
    """The modules of the text model whose name ends in `suffix` and that are `torch.nn.Linear` itself.

    A subclass is left out: a 4-bit layer is one, and its weight is packed bytes, not the matrix that `fp32_forward` reads.
    """
    return [(name, mod) for name, mod in model.named_modules()
            if "language_model." in name and name.endswith(suffix) and type(mod) is torch.nn.Linear]


def fp32_forward(mod: torch.nn.Linear):
    """A forward for `mod` in float32. Autocast is switched off around it: inside a bf16 step it casts the result back."""
    def forward(x: torch.Tensor) -> torch.Tensor:
        with torch.autocast(device_type=x.device.type, enabled=False):
            return F.linear(x.float(), mod.weight.float(), None if mod.bias is None else mod.bias.float())
    return forward
