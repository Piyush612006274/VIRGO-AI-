"""Train a local conversation adapter from bounded Gemini chat examples."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import threading
from pathlib import Path

_training_lock = threading.Lock()


def collect_examples(paths: list[Path], sessions_path: Path | None = None) -> list[tuple[str, str]]:
    from virgo.capabilities.learning.teacher_examples import _SECRET

    rows = []
    seen = set()
    for path in paths:
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                item = json.loads(line)
            except ValueError:
                continue
            prompt = str(item.get("prompt", "")).strip()
            answer = str(item.get("answer", "")).strip()
            if (not prompt or not answer or item.get("teacher") != "gemini"
                    or _SECRET.search(prompt) or _SECRET.search(answer)):
                continue
            key = prompt.casefold()
            if key in seen:
                continue
            seen.add(key)
            rows.append((prompt[:1200], answer[:1600]))
    if sessions_path is not None and sessions_path.is_file():
        with sqlite3.connect(sessions_path) as database:
            messages = database.execute(
                "SELECT session_id, role, text FROM messages WHERE role IN ('user','assistant') ORDER BY session_id, sequence"
            )
            pending = None
            last_session = None
            for session_id, role, text in messages:
                if session_id != last_session:
                    pending = None
                    last_session = session_id
                if role == "user":
                    pending = text.strip()
                elif role == "assistant" and pending:
                    response = text.strip()
                    if (pending.casefold() not in seen and response
                            and not response.startswith("I learned from our recent conversation.")
                            and not _SECRET.search(pending) and not _SECRET.search(response)):
                        seen.add(pending.casefold())
                        rows.append((pending[:1200], response[:1600]))
                    pending = None
    return rows


def train_conversation_adapter(base_dir: Path, data_root: Path, sources: list[Path]) -> dict:
    if not _training_lock.acquire(blocking=False):
        return {"activated": False, "skipped": "training already in progress"}
    try:
        return _train_conversation_adapter(base_dir, data_root, sources)
    finally:
        _training_lock.release()


def _train_conversation_adapter(base_dir: Path, data_root: Path, sources: list[Path]) -> dict:
    rows = collect_examples(sources, data_root.parent.parent / "sessions" / "virgo.sqlite3")
    if len(rows) < 2:
        raise ValueError("Need one example for training and a separate example for evaluation")
    if not (base_dir / "manifest.json").is_file():
        raise FileNotFoundError("Local Virgo SLM artifact is unavailable")

    import torch
    from safetensors.torch import save_file
    from transformers import AutoModelForCausalLM, AutoTokenizer

    from virgo.capabilities.learning.self_build_sft import attach_lora, load_adapter, mean_loss
    torch.set_num_threads(4)
    torch.manual_seed(7)
    tokenizer = AutoTokenizer.from_pretrained(
        base_dir, local_files_only=True, trust_remote_code=False
    )
    model = AutoModelForCausalLM.from_pretrained(
        base_dir, local_files_only=True, trust_remote_code=False,
        use_safetensors=True,
    )
    adapters = attach_lora(model)
    existing_adapter = data_root / "adapter.safetensors"
    if existing_adapter.is_file():
        load_adapter(adapters, existing_adapter)

    def encode(prompt: str, answer: str):
        prefix = tokenizer.apply_chat_template(
            [{"role": "user", "content": prompt}], tokenize=True,
            add_generation_prompt=True,
        )[-320:]
        suffix = tokenizer.encode(
            answer + tokenizer.eos_token, add_special_tokens=False
        )[:320]
        ids = torch.tensor([prefix + suffix], dtype=torch.long)
        labels = ids.clone()
        labels[:, :len(prefix)] = -100
        return ids, labels

    heldout_rows = rows[::5]
    training_rows = [row for index, row in enumerate(rows) if index % 5]
    training = [encode(*row) for row in training_rows]
    heldout = [encode(*row) for row in heldout_rows]
    before = mean_loss(model, heldout)
    optimizer = torch.optim.AdamW(
        [parameter for parameter in model.parameters() if parameter.requires_grad],
        lr=0.0002,
    )
    examples_per_epoch = len(training)
    epochs = max(1, min(3, 24 // examples_per_epoch))
    model.train()
    for _ in range(epochs):
        for ids, labels in training:
            optimizer.zero_grad(set_to_none=True)
            loss = model(input_ids=ids, labels=labels).loss
            loss.backward()
            optimizer.step()
    after = mean_loss(model, heldout)
    report = {
        "examples": len(rows),
        "training_examples": len(training),
        "heldout_examples": len(heldout),
        "epochs": epochs,
        "heldout_loss_before": before,
        "heldout_loss_after": after,
        "activated": after < before,
    }
    data_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="virgo-chat-adapter-", dir=data_root) as directory:
        candidate = Path(directory) / "adapter.safetensors"
        weights = {}
        for name, adapter in adapters.items():
            weights[name + ".a"] = adapter.a.detach().contiguous().cpu()
            weights[name + ".b"] = adapter.b.detach().contiguous().cpu()
        save_file(weights, str(candidate))
        if report["activated"]:
            candidate.replace(data_root / "adapter.safetensors")
    temporary = data_root / "report.tmp"
    temporary.write_text(json.dumps(report, indent=2), encoding="utf-8")
    temporary.replace(data_root / "report.json")
    return report


def default_training_paths(data_directory: Path) -> list[Path]:
    source_root = Path(__file__).resolve().parents[4]
    return [
        data_directory / "learning" / "teacher_candidates.jsonl",
        source_root / "data" / "learning" / "teacher_candidates.jsonl",
        source_root / "Frontend" / "data" / "learning" / "teacher_candidates.jsonl",
        source_root / "Backend" / "data" / "learning" / "teacher_candidates.jsonl",
    ]
