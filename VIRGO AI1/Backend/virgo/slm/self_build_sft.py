"""Small CPU LoRA experiment for one-file self-build proposals.

The adapter is a candidate artifact only; training never activates it.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import torch
from torch import nn
from torch.nn import functional as F
from transformers import AutoModelForCausalLM, AutoTokenizer
from safetensors.torch import load_file, save_file


class LoRALinear(nn.Module):
    def __init__(self, base: nn.Linear, rank: int = 4) -> None:
        super().__init__()
        self.base = base
        self.a = nn.Parameter(torch.empty(rank, base.in_features))
        self.b = nn.Parameter(torch.zeros(base.out_features, rank))
        nn.init.normal_(self.a, std=0.01)
        self.scale = 2.0 / rank

    def forward(self, values: torch.Tensor) -> torch.Tensor:
        return self.base(values) + F.linear(F.linear(values, self.a), self.b) * self.scale


def attach_lora(model: nn.Module) -> dict[str, LoRALinear]:
    for parameter in model.parameters():
        parameter.requires_grad_(False)
    adapters = {}
    for index, layer in enumerate(model.model.layers):
        for name in ("q_proj", "v_proj"):
            original = getattr(layer.self_attn, name)
            adapter = LoRALinear(original)
            setattr(layer.self_attn, name, adapter)
            adapters[f"layers.{index}.{name}"] = adapter
    return adapters


def load_adapter(adapters: dict[str, LoRALinear], path: Path) -> None:
    weights = load_file(str(path))
    for name, adapter in adapters.items():
        adapter.a.data.copy_(weights[name + ".a"])
        adapter.b.data.copy_(weights[name + ".b"])


def examples() -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """Verified tiny Python edits; held-out values are never used in training."""
    rows = []
    target = "Backend/virgo/feature.py"
    for name in ("VALUE", "COUNT", "LIMIT", "RETRIES"):
        for old, new in ((1, 2), (3, 4), (5, 6), (7, 8)):
            original = f"{name} = {old}\n"
            proposed = f"{name} = {new}\n"
            tree = ast.parse(proposed)
            assert len(tree.body) == 1 and isinstance(tree.body[0], ast.Assign)
            prompt = (
                "Return exactly one JSON object with keys target and proposed_content. "
                "Do not include markdown or explanation.\n"
                f"Approved target: {target}\n"
                f"Task: change {name} from {old} to {new}.\n"
                f"Existing content: {original}"
            )
            completion = json.dumps({"target": target, "proposed_content": proposed})
            rows.append((prompt, completion))
    # Each split covers all four variable names; held-out number pair is unseen.
    train = [row for index, row in enumerate(rows) if index % 4 != 3]
    heldout = [row for index, row in enumerate(rows) if index % 4 == 3]
    edits = (
        ("Frontend/apps/desktop/labels.py", "Change the button label to Save draft.",
         'LABEL = "Save"\n', 'LABEL = "Save draft"\n'),
        ("Backend/virgo/math_utils.py", "Fix add so it adds rather than subtracts.",
         "def add(a, b):\n    return a - b\n", "def add(a, b):\n    return a + b\n"),
        ("Backend/virgo/defaults.py", "Enable notifications and keep the existing retry count.",
         "NOTIFY = False\nRETRIES = 3\n", "NOTIFY = True\nRETRIES = 3\n"),
        ("Frontend/apps/desktop/status.py", "Change the status text to Ready to work.",
         'STATUS = "Ready"\n', 'STATUS = "Ready to work"\n'),
        ("Backend/virgo/limits.py", "Fix too_large so it returns True only above the limit.",
         "def too_large(value, limit):\n    return value < limit\n",
         "def too_large(value, limit):\n    return value > limit\n"),
        ("Backend/virgo/preferences.py", "Disable sound and preserve the window width.",
         "SOUND = True\nWIDTH = 800\n", "SOUND = False\nWIDTH = 800\n"),
    )
    extra_training = [
        (f"Frontend/apps/desktop/{name}.py", f'Set TITLE to "{new}" and preserve THEME.',
         f'TITLE = "{old}"\nTHEME = "dark"\n', f'TITLE = "{new}"\nTHEME = "dark"\n')
        for name, old, new in (
            ("header", "Home", "Your workspace"), ("panel", "Review", "Review changes"),
            ("footer", "Busy", "Almost done"), ("dialog", "Exit", "Close window"),
        )
    ]
    extra_training += [
        (f"Backend/virgo/{name}.py", task,
         f"def {name}(value, threshold):\n    return value {old} threshold\n",
         f"def {name}(value, threshold):\n    return value {new} threshold\n")
        for name, task, old, new in (
            ("exceeds", "Return True strictly above the threshold.", "<=", ">"),
            ("under", "Return True strictly below the threshold.", ">", "<"),
            ("at_least", "Include equality in the lower bound.", ">", ">="),
            ("at_most", "Include equality in the upper bound.", "<", "<="),
        )
    ]
    extra_training += [
        (f"Backend/virgo/{name}.py", f"Set {flag} to {new} and preserve the other settings.",
         f"{flag} = {not new}\n{other} = {value}\n",
         f"{flag} = {new}\n{other} = {value}\n")
        for name, flag, new, other, value in (
            ("audio", "MUTED", True, "VOLUME", 75), ("layout", "COMPACT", False, "HEIGHT", 600),
            ("alerts", "ALERTS", False, "TIMEOUT", 10), ("display", "ANIMATE", True, "FPS", 24),
        )
    ]
    for index, (target, task, original, proposed) in enumerate((*edits, *extra_training)):
        ast.parse(proposed)
        prompt = (
            "Return exactly one JSON object with keys target and proposed_content. "
            "Do not include markdown or explanation.\n"
            f"Approved target: {target}\nTask: {task}\nExisting content: {original}"
        )
        row = (prompt, json.dumps({"target": target, "proposed_content": proposed}))
        (heldout if 3 <= index < len(edits) else train).append(row)
    return train, heldout


def encode(tokenizer, prompt: str, completion: str) -> tuple[torch.Tensor, torch.Tensor]:
    prefix = tokenizer.apply_chat_template(
        [{"role": "user", "content": prompt}], tokenize=True,
        add_generation_prompt=True,
    )
    suffix = tokenizer.encode(completion + tokenizer.eos_token, add_special_tokens=False)
    ids = torch.tensor([prefix + suffix], dtype=torch.long)
    labels = ids.clone()
    labels[:, :len(prefix)] = -100
    return ids, labels


def mean_loss(model, data) -> float:
    model.eval()
    with torch.no_grad():
        return sum(float(model(input_ids=ids, labels=labels).loss) for ids, labels in data) / len(data)


def train(base_dir: Path, output_dir: Path, *, epochs: int = 2) -> dict:
    if not (base_dir / "manifest.json").is_file():
        raise FileNotFoundError("Reviewed Virgo SLM artifact is required")
    torch.set_num_threads(4)
    torch.manual_seed(7)
    tokenizer = AutoTokenizer.from_pretrained(base_dir, local_files_only=True, trust_remote_code=False)
    model = AutoModelForCausalLM.from_pretrained(
        base_dir, local_files_only=True, trust_remote_code=False, use_safetensors=True,
    )
    adapters = attach_lora(model)
    train_rows, heldout_rows = examples()
    training = [encode(tokenizer, *row) for row in train_rows]
    heldout = [encode(tokenizer, *row) for row in heldout_rows]
    before = mean_loss(model, heldout)
    optimizer = torch.optim.AdamW(
        [parameter for parameter in model.parameters() if parameter.requires_grad],
        lr=0.001,
    )
    for _ in range(epochs):
        model.train()
        for ids, labels in training:
            optimizer.zero_grad(set_to_none=True)
            loss = model(input_ids=ids, labels=labels).loss
            loss.backward()
            optimizer.step()
    after = mean_loss(model, heldout)
    output_dir.mkdir(parents=True, exist_ok=True)
    weights = {}
    for name, adapter in adapters.items():
        weights[name + ".a"] = adapter.a.detach().contiguous().cpu()
        weights[name + ".b"] = adapter.b.detach().contiguous().cpu()
    save_file(weights, str(output_dir / "adapter.safetensors"))
    report = {
        "status": "candidate_not_active", "base_model": str(base_dir),
        "train_examples": len(training), "heldout_examples": len(heldout),
        "epochs": epochs, "heldout_loss_before": before, "heldout_loss_after": after,
        "heldout_loss_improved": after < before,
        "capability_verified": False,
    }
    (output_dir / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def evaluate_generation(base_dir: Path, adapter_dir: Path) -> dict:
    torch.set_num_threads(4)
    tokenizer = AutoTokenizer.from_pretrained(base_dir, local_files_only=True, trust_remote_code=False)
    model = AutoModelForCausalLM.from_pretrained(
        base_dir, local_files_only=True, trust_remote_code=False, use_safetensors=True,
    )
    adapters = attach_lora(model)
    load_adapter(adapters, adapter_dir / "adapter.safetensors")
    model.eval()
    _, heldout = examples()
    details = []
    for prompt, expected in heldout:
        prefix = tokenizer.apply_chat_template(
            [{"role": "user", "content": prompt}], tokenize=True,
            add_generation_prompt=True, return_tensors="pt",
        )
        with torch.inference_mode():
            output = model.generate(
                input_ids=prefix, attention_mask=torch.ones_like(prefix),
                max_new_tokens=96, do_sample=False,
                pad_token_id=tokenizer.eos_token_id,
            )
        text = tokenizer.decode(output[0][prefix.shape[-1]:], skip_special_tokens=True).strip()
        exact = False
        try:
            value = json.loads(text)
            expected_value = json.loads(expected)
            exact = value == expected_value
            valid = (
                value["target"] == expected_value["target"]
                and ast.dump(ast.parse(value["proposed_content"]))
                == ast.dump(ast.parse(expected_value["proposed_content"]))
            )
        except (ValueError, TypeError, KeyError, SyntaxError):
            valid = False
        details.append({"task": prompt.split("Task: ", 1)[1].splitlines()[0],
                        "correct": valid, "exact": exact, "output": text[:300]})
    report = json.loads((adapter_dir / "report.json").read_text(encoding="utf-8"))
    report["heldout_exact_passes"] = sum(row["exact"] for row in details)
    report["heldout_semantic_passes"] = sum(row["correct"] for row in details)
    report["heldout_exact_total"] = len(details)
    report["micro_edit_verified"] = all(row["correct"] for row in details)
    report["capability_verified"] = False  # This is not a general self-upgrade evaluation.
    report["generation_details"] = details
    (adapter_dir / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("train", "evaluate"))
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=2)
    args = parser.parse_args()
    result = (train(args.base, args.output, epochs=args.epochs)
              if args.command == "train" else evaluate_generation(args.base, args.output))
    print(json.dumps(result), flush=True)
