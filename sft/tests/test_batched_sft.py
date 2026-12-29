from types import SimpleNamespace

import pytest
import torch
from sft.batched_sft import MixedBatchLoss, Qwen3_5ForConditionalGeneration, make_collator
from sft.trainer_utils import AssistantTrainer
from transformers import Qwen3_5Config


class BatchedTrainer(MixedBatchLoss, AssistantTrainer):
    def __init__(self):
        self.accelerator = SimpleNamespace(num_processes=1)


@pytest.mark.parametrize("size", [2, 4])
def test_action_only_loss_uses_every_row(size):
    config = Qwen3_5Config(
        text_config=dict(
            vocab_size=64,
            hidden_size=32,
            intermediate_size=48,
            num_hidden_layers=1,
            num_attention_heads=2,
            num_key_value_heads=1,
            head_dim=16,
            layer_types=["full_attention"],
        ),
        vision_config=dict(depth=1, hidden_size=32, intermediate_size=48, num_heads=2, out_hidden_size=32),
    )
    model = Qwen3_5ForConditionalGeneration(config).eval()
    rows = []
    for i in range(size):
        ids = torch.arange(1, i + 5).unsqueeze(0)
        labels = ids.clone()
        labels[:, :3] = -100
        rows.append(
            dict(input_ids=ids, labels=labels, attention_mask=ids.ne(0), mm_token_type_ids=torch.zeros_like(ids))
        )
    batch = make_collator(0)(rows)
    labels = batch["labels"][:, 1:]
    logits = model(**{k: v for k, v in batch.items() if k != "labels"}, use_cache=False).logits[:, :-1]
    expected = torch.nn.functional.cross_entropy(logits.transpose(1, 2), labels)
    trainer = BatchedTrainer()
    actual = trainer.compute_loss(model, dict(batch), num_items_in_batch=labels.ne(-100).sum())
    torch.testing.assert_close(actual, expected)
    weight = model.lm_head.weight
    torch.testing.assert_close(torch.autograd.grad(actual, weight)[0], torch.autograd.grad(expected, weight)[0])
    torch.testing.assert_close(trainer.compute_loss(model, batch), expected)
