"""The parts of train/run_lora.py that need torch and no model (#110). Skipped where torch is not installed, as in CI."""
import pytest

torch = pytest.importorskip("torch")
F = torch.nn.functional

from train.chat_mask import IGNORE  # noqa: E402
from train.torch_ops import fp32_forward, plain_linears, weighted_token_loss  # noqa: E402


def _batch(tokens=9, vocab=7):
    torch.manual_seed(3407)
    logits = torch.randn(1, tokens, vocab)
    labels = torch.tensor([[IGNORE, IGNORE, 3, 1, IGNORE, 4, 0, 2, 6]])
    return logits, labels


def test_equal_weights_give_the_mean_cross_entropy_of_the_default_path():
    logits, labels = _batch()
    default = F.cross_entropy(logits[0, :-1], labels[0, 1:], ignore_index=IGNORE)
    assert torch.allclose(weighted_token_loss(logits, labels, torch.ones(1, 9)), default, atol=1e-6)


def test_a_weight_scales_the_loss_of_its_token_and_the_divisor_stays_the_token_count():
    logits, labels = _batch()
    weights = torch.tensor([[0, 0, 0.5, 0.5, 0, 1, 1, 1, 1]])
    per_token = -torch.log_softmax(logits[0, :-1], -1)[torch.arange(8), labels[0, 1:].clamp(min=0)]
    taught = labels[0, 1:] != IGNORE
    expected = (per_token * weights[0, 1:])[taught].sum() / taught.sum()
    assert torch.allclose(weighted_token_loss(logits, labels, weights), expected, atol=1e-6)


def test_the_tokens_of_the_accumulated_group_are_the_divisor_when_the_trainer_counts_them():
    logits, labels = _batch()
    alone = weighted_token_loss(logits, labels, torch.ones(1, 9))
    for items in (60, torch.tensor(60)):  # the trainer passes a tensor
        assert torch.allclose(weighted_token_loss(logits, labels, torch.ones(1, 9), items=items), alone * 6 / 60, atol=1e-6)


def test_small_chunks_give_the_same_loss_and_gradient_as_one_pass():
    logits, labels = _batch()
    weights = torch.tensor([[0, 0, 0.7, 0.7, 0, 1, 1, 1, 1]])
    a, b = logits.clone().requires_grad_(), logits.clone().requires_grad_()
    weighted_token_loss(a, labels, weights, chunk=1).backward()
    weighted_token_loss(b, labels, weights, chunk=4096).backward()
    assert torch.allclose(a.grad, b.grad, atol=1e-6) and a.grad[0, -1].abs().sum() == 0  # the last position predicts nothing


def test_half_precision_logits_are_scored_in_float32():
    logits, labels = _batch()
    assert weighted_token_loss(logits.to(torch.bfloat16), labels, torch.ones(1, 9)).dtype == torch.float32


def test_the_router_projection_stays_float32_inside_a_half_precision_step():
    gate = torch.nn.Linear(16, 8, bias=False).to(torch.bfloat16)
    x = torch.randn(2, 5, 16, dtype=torch.bfloat16)
    gate.forward = fp32_forward(gate)
    with torch.autocast(device_type="cpu", dtype=torch.bfloat16):
        out = gate(x)
    assert out.dtype == torch.float32
    assert torch.allclose(out, F.linear(x.float(), gate.weight.float()), atol=1e-6)


def test_only_a_plain_linear_under_the_given_name_is_a_router_to_patch():
    class Packed(torch.nn.Linear):  # stands in for a 4-bit layer: a Linear subclass whose weight is no float matrix
        pass

    class Block(torch.nn.Module):
        def __init__(self, gate):
            super().__init__()
            self.mlp = torch.nn.Module()
            self.mlp.gate = gate
            self.mlp.other = torch.nn.Linear(4, 4)

    model = torch.nn.Module()
    model.language_model = torch.nn.Module()
    model.language_model.layers = torch.nn.ModuleList([Block(torch.nn.Linear(4, 4)), Block(Packed(4, 4)), Block(torch.nn.ReLU())])
    assert [name for name, _ in plain_linears(model, ".mlp.gate")] == ["language_model.layers.0.mlp.gate"]
