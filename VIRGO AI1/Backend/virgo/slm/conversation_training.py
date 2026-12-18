"""Versioned adapters from reviewed conversations or an isolated synthetic curriculum."""

from __future__ import annotations

import hashlib
import json
import os
import random
import shutil
import threading
from datetime import UTC, datetime
from pathlib import Path
from time import sleep

from virgo.slm.conversation_dataset import (
    MIN_EVALUATION_EXAMPLES,
    MIN_TRAIN_EXAMPLES,
    REQUIRED_EVALUATION_CATEGORIES,
    review_file,
    reviewed_dataset,
)

_training_lock = threading.Lock()
MIN_AVAILABLE_MEMORY_BYTES = 2 * 1024**3
MAX_TRAINING_THREADS = 2


def collect_examples(paths: list[Path], sessions_path: Path | None = None) -> list[tuple[str, str]]:
    """Return only examples explicitly approved for the train split.

    ``sessions_path`` is accepted for API compatibility but deliberately ignored;
    raw chat history and pending teacher candidates are never training sources.
    """
    del sessions_path
    rows: list[tuple[str, str]] = []
    seen: set[str] = set()
    from virgo.capabilities.learning.teacher_examples import _EMAIL, _PHONE, _SECRET

    for path in paths:
        if not Path(path).is_file():
            continue
        latest: dict[str, dict] = {}
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if not isinstance(item, dict):
                continue
            example_id = item.get("example_id")
            if isinstance(example_id, str) and example_id:
                latest[example_id] = item
        for item in latest.values():
            if item.get("review_status") != "approved" or item.get("split") != "train":
                continue
            prompt = str(item.get("prompt", "")).strip()
            answer = str(item.get("answer", "")).strip()
            if not prompt or not answer or any(
                pattern.search(prompt + "\n" + answer)
                for pattern in (_SECRET, _EMAIL, _PHONE)
            ):
                continue
            key = " ".join(prompt.casefold().split())
            if key in seen:
                continue
            seen.add(key)
            rows.append((prompt[:1200], answer[:1600]))
    return rows


def _available_memory_bytes() -> int | None:
    try:
        import psutil

        return int(psutil.virtual_memory().available)
    except ImportError:
        pass
    if os.name == "nt":
        import ctypes

        class _MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = _MemoryStatus()
        status.dwLength = ctypes.sizeof(status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return int(status.ullAvailPhys)
    return None


def training_resource_status() -> dict:
    available = _available_memory_bytes()
    return {
        "available_memory_bytes": available,
        "minimum_memory_bytes": MIN_AVAILABLE_MEMORY_BYTES,
        "threads": MAX_TRAINING_THREADS,
        "ready": available is not None and available >= MIN_AVAILABLE_MEMORY_BYTES,
        "reason": (
            "Ready" if available is not None and available >= MIN_AVAILABLE_MEMORY_BYTES
            else "Training waits for at least 2 GiB of available RAM."
        ),
    }


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _write_json_atomic(path: Path, value: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def _append_history(data_root: Path, report: dict) -> None:
    path = data_root / "history.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(report, ensure_ascii=False) + "\n")


def list_training_history(data_root: Path) -> list[dict]:
    path = Path(data_root) / "history.jsonl"
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            rows.append(value)
    return list(reversed(rows))


def _training_dataset(review_paths: list[Path]) -> dict:
    datasets = [reviewed_dataset(Path(path)) for path in review_paths if Path(path).is_file()]
    if not datasets:
        raise ValueError("No reviewed conversation examples are available yet.")
    train_rows = [row for dataset in datasets for row in dataset["train"]]
    evaluation_rows = [row for dataset in datasets for row in dataset["evaluation"]]
    if len(train_rows) < MIN_TRAIN_EXAMPLES:
        raise ValueError(f"Need at least {MIN_TRAIN_EXAMPLES} approved training examples.")
    if len(evaluation_rows) < MIN_EVALUATION_EXAMPLES:
        raise ValueError(
            f"Need at least {MIN_EVALUATION_EXAMPLES} separately approved evaluation examples."
        )
    categories = {category for row in evaluation_rows for category in row.get("categories", [])}
    missing = REQUIRED_EVALUATION_CATEGORIES - categories
    if missing:
        raise ValueError("Evaluation set needs: " + ", ".join(sorted(missing)))
    digest = hashlib.sha256()
    for row in sorted(train_rows + evaluation_rows, key=lambda item: item["example_id"]):
        digest.update(row["example_id"].encode("utf-8"))
        digest.update(row["prompt"].encode("utf-8"))
        digest.update(row["answer"].encode("utf-8"))
    return {
        "train": train_rows,
        "evaluation": evaluation_rows,
        "dataset_hash": digest.hexdigest(),
        "evaluation_categories": sorted(categories),
    }


def train_conversation_adapter(
    base_dir: Path,
    data_root: Path,
    sources: list[Path],
    *,
    pause_event: threading.Event | None = None,
    cancel_event: threading.Event | None = None,
    max_epochs: int | None = None,
    learning_rate: float = 0.0001,
) -> dict:
    if not _training_lock.acquire(blocking=False):
        return {"activated": False, "status": "skipped", "skipped": "training already in progress"}
    try:
        return _train_conversation_adapter(
            base_dir, data_root, sources,
            pause_event=pause_event, cancel_event=cancel_event, max_epochs=max_epochs,
            learning_rate=learning_rate,
        )
    finally:
        _training_lock.release()


def train_companion(directory: Path, *, max_epochs: int, learning_rate: float) -> dict:
    """Explicit CLI run. Never read the user's chat, review or teacher data here."""
    from virgo.slm.provider import VirgoSLMProvider

    base = directory / "models" / "virgo-slm"
    if not _training_lock.acquire(blocking=False):
        raise RuntimeError("Another training run is in progress.")
    try:
        if not VirgoSLMProvider(base).list_models():
            raise RuntimeError("Missing or invalid local model.")
        return _train_conversation_adapter(
            base, directory / "learning" / "conversation_adapter", [],
            synthetic=True, max_epochs=max_epochs, learning_rate=learning_rate,
        )
    finally:
        _training_lock.release()


def _train_conversation_adapter(
    base_dir: Path,
    data_root: Path,
    sources: list[Path],
    *,
    synthetic: bool = False,
    pause_event: threading.Event | None = None,
    cancel_event: threading.Event | None = None,
    max_epochs: int | None = None,
    learning_rate: float = 0.0001,
) -> dict:
    if isinstance(learning_rate, bool) or not isinstance(learning_rate, (int, float)) or not 0 < learning_rate <= 0.001:
        raise ValueError("Learning rate must be above zero and at most 0.001.")
    from virgo.slm.companion import LOCAL_INSTRUCTION, synthetic_dataset

    if synthetic:
        dataset = synthetic_dataset()
        # Short sequences, single examples and gradient checkpointing only for
        # this fixed 135M pack. Leave the normal desktop RAM guard unchanged.
        if _read_json(base_dir / "manifest.json").get("base_model") != "HuggingFaceTB/SmolLM2-135M-Instruct":
            raise ValueError("The companion pack requires SmolLM2-135M-Instruct.")
        available = _available_memory_bytes()
        minimum = 1024**3
        ready = (available or 0) >= minimum
        resources = dict(available_memory_bytes=available, minimum_memory_bytes=minimum,
                         threads=4, ready=ready,
                         reason="Ready" if ready else "Short-sequence training needs at least 1 GiB of free RAM.")
    else:
        dataset = _training_dataset(sources)
        resources = training_resource_status()
    if not resources["ready"]:
        raise RuntimeError(resources["reason"])
    if not (base_dir / "manifest.json").is_file():
        raise FileNotFoundError("Local Virgo SLM artifact is unavailable")

    import torch
    from safetensors.torch import save_file
    from transformers import AutoModelForCausalLM, AutoTokenizer

    from virgo.slm.conversation_evaluation import (
        compare_evaluations,
        evaluate_outputs,
        generate_outputs,
    )
    from virgo.slm.self_build_sft import attach_lora, load_adapter, mean_loss

    torch.set_num_threads(resources["threads"])
    try:
        torch.set_num_interop_threads(1)
    except RuntimeError:
        pass
    torch.manual_seed(7)
    tokenizer = AutoTokenizer.from_pretrained(
        base_dir, local_files_only=True, trust_remote_code=False
    )
    model = AutoModelForCausalLM.from_pretrained(
        base_dir,
        local_files_only=True,
        trust_remote_code=False,
        use_safetensors=True,
        low_cpu_mem_usage=True,
    )
    if synthetic:
        model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    adapters = attach_lora(model)
    active_adapter = Path(data_root) / "adapter.safetensors"
    if active_adapter.is_file():
        load_adapter(adapters, active_adapter)

    def encode(prompt: str, answer: str):
        prefix = tokenizer.apply_chat_template(
            [{"role": "system", "content": LOCAL_INSTRUCTION},
             {"role": "user", "content": prompt}],
            tokenize=True,
            add_generation_prompt=True,
        )[-320:]
        suffix = tokenizer.encode(
            answer + tokenizer.eos_token, add_special_tokens=False
        )[:320]
        if synthetic and len(prefix) + len(suffix) > 180:
            raise ValueError("Synthetic example exceeds short-sequence memory budget.")
        ids = torch.tensor([prefix + suffix], dtype=torch.long)
        labels = ids.clone()
        labels[:, :len(prefix)] = -100
        return ids, labels

    training_rows = dataset["train"]
    heldout_rows = dataset["evaluation"]
    training = [encode(row["prompt"], row["answer"]) for row in training_rows]
    heldout = [encode(row["prompt"], row["answer"]) for row in heldout_rows]
    before_loss = mean_loss(model, heldout)
    before_outputs = generate_outputs(model, tokenizer)
    before_quality = evaluate_outputs(before_outputs)
    optimizer = torch.optim.AdamW(
        [parameter for parameter in model.parameters() if parameter.requires_grad],
        lr=learning_rate,
    )
    epochs = max(1, min(3, 24 // len(training)))
    if max_epochs is not None:
        if type(max_epochs) is not int or not 1 <= max_epochs <= 3:
            raise ValueError("Training epochs must be between 1 and 3.")
        epochs = max_epochs
    scheduler = (
        torch.optim.lr_scheduler.CosineAnnealingLR(
            optimizer, T_max=epochs * len(training), eta_min=learning_rate / 5
        ) if synthetic else None
    )
    for epoch in range(epochs):
        if synthetic:
            random.Random(7 + epoch).shuffle(training)
            print(f"Starting epoch {epoch + 1}/{epochs} on {len(training)} examples", flush=True)
        model.train()
        for ids, labels in training:
            while pause_event is not None and pause_event.is_set():
                if cancel_event is not None and cancel_event.is_set():
                    raise InterruptedError("Training cancelled at a safe pause boundary.")
                sleep(0.2)
            if cancel_event is not None and cancel_event.is_set():
                raise InterruptedError("Training cancelled at a safe batch boundary.")
            optimizer.zero_grad(set_to_none=True)
            loss = model(input_ids=ids, labels=labels, use_cache=False).loss
            loss.backward()
            if scheduler:
                torch.nn.utils.clip_grad_norm_(
                    optimizer.param_groups[0]["params"], 1.0, error_if_nonfinite=True
                )
            optimizer.step()
            if scheduler:
                scheduler.step()
    after_loss = mean_loss(model, heldout)
    after_outputs = generate_outputs(model, tokenizer)
    after_quality = evaluate_outputs(after_outputs)
    quality = compare_evaluations(before_quality, after_quality)
    samples = {}
    if synthetic:
        samples = generate_outputs(model, tokenizer, [
            {"id": row["prompt"], "prompt": row["prompt"]} for row in heldout_rows
        ])
    loss_improved = after_loss < before_loss - 1e-6
    activated = loss_improved and quality["passed"]

    root = Path(data_root)
    root.mkdir(parents=True, exist_ok=True)
    version_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + dataset["dataset_hash"][:10]
    version_dir = root / "versions" / version_id
    version_dir.mkdir(parents=True, exist_ok=False)
    candidate_path = version_dir / "candidate_adapter.safetensors"
    weights = {}
    for name, adapter in adapters.items():
        weights[name + ".a"] = adapter.a.detach().contiguous().cpu()
        weights[name + ".b"] = adapter.b.detach().contiguous().cpu()
    save_file(weights, str(candidate_path))

    report = {
        "version_id": version_id,
        "created_at": datetime.now(UTC).isoformat(),
        "status": "active" if activated else "rejected",
        "source": "synthetic_companion" if synthetic else "reviewed_conversations",
        "heldout_generations": samples,
        "schedule": "cosine" if scheduler else "constant",
        "activated": activated,
        "dataset_hash": dataset["dataset_hash"],
        "training_examples": len(training_rows),
        "evaluation_examples": len(heldout_rows),
        "evaluation_categories": dataset["evaluation_categories"],
        "epochs": epochs,
        "learning_rate": learning_rate,
        "heldout_loss_before": before_loss,
        "heldout_loss_after": after_loss,
        "heldout_loss_improved": loss_improved,
        "fixed_evaluation": quality,
        "fixed_evaluation_outputs": {"before": before_outputs, "after": after_outputs},
        "resource_limits": resources,
        "candidate_artifact": str(candidate_path),
    }
    _write_json_atomic(version_dir / "dataset.json", {
        "dataset_hash": dataset["dataset_hash"],
        "training_candidate_ids": [row["example_id"] for row in training_rows],
        "evaluation_candidate_ids": [row["example_id"] for row in heldout_rows],
        "training_count": len(training_rows),
        "evaluation_count": len(heldout_rows),
        "evaluation_categories": dataset["evaluation_categories"],
    })

    active_state = _read_json(root / "active.json")
    previous_version = active_state.get("version_id")
    if activated:
        if active_adapter.is_file() and not previous_version:
            legacy_id = "legacy-" + hashlib.sha256(active_adapter.read_bytes()).hexdigest()[:12]
            legacy_dir = root / "versions" / legacy_id
            legacy_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(active_adapter, legacy_dir / "adapter.safetensors")
            _write_json_atomic(legacy_dir / "report.json", {
                "version_id": legacy_id, "status": "preserved_legacy_active",
                "activated": True, "created_at": datetime.now(UTC).isoformat(),
            })
            previous_version = legacy_id
        shutil.copy2(candidate_path, version_dir / "adapter.safetensors")
        temporary_adapter = root / "adapter.safetensors.tmp"
        shutil.copy2(candidate_path, temporary_adapter)
        os.replace(temporary_adapter, active_adapter)
        _write_json_atomic(root / "active.json", {
            "version_id": version_id,
            "previous_version_id": previous_version,
            "activated_at": datetime.now(UTC).isoformat(),
            "dataset_hash": dataset["dataset_hash"],
        })
    _write_json_atomic(version_dir / "report.json", report)
    _write_json_atomic(root / "report.json", report)
    _append_history(root, report)
    return report


def rollback_to_previous(data_root: Path) -> dict:
    root = Path(data_root)
    active = _read_json(root / "active.json")
    current_version = active.get("version_id")
    previous_version = active.get("previous_version_id")
    if not current_version or not previous_version:
        raise ValueError("There is no previous verified adapter to roll back to.")
    source = root / "versions" / previous_version / "adapter.safetensors"
    if not source.is_file():
        raise FileNotFoundError("The previous adapter snapshot is unavailable.")
    temporary = root / "adapter.safetensors.tmp"
    shutil.copy2(source, temporary)
    os.replace(temporary, root / "adapter.safetensors")
    updated = {
        "version_id": previous_version,
        "previous_version_id": current_version,
        "activated_at": datetime.now(UTC).isoformat(),
        "rollback_from": current_version,
    }
    _write_json_atomic(root / "active.json", updated)
    event = {
        "version_id": previous_version,
        "status": "rollback",
        "activated": True,
        "rollback_from": current_version,
        "created_at": datetime.now(UTC).isoformat(),
    }
    _append_history(root, event)
    return event


def default_training_paths(data_directory: Path) -> list[Path]:
    """The user's workspace review ledger is the only training source."""
    return [review_file(data_directory)]
