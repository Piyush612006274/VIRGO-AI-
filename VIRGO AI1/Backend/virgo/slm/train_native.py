"""Rebuild the small, standalone Virgo language model on CPU or CUDA."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from time import perf_counter, sleep

from virgo.slm.native import NAME, START, END, PAD, NativeProvider, Vocabulary, activate, checksum, generate, model_writer, network
from virgo.slm.conversation_evaluation import FIXED_EVALUATION_CASES, evaluate_outputs

_lock = Lock()


def write(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf8")


def train(directory, *, epochs=32, seed=31, pause=None, cancel=None, progress=print,
          continue_version=None):
    if not _lock.acquire(blocking=False):
        raise RuntimeError("Native training already running")
    try:
        with model_writer(Path(directory) / "models" / "virgo-native"):
            return _train(Path(directory), epochs, seed, pause, cancel, progress, continue_version)
    finally:
        _lock.release()


def _train(directory, epochs, seed, pause, cancel, progress, continue_version):
    import torch
    from torch.nn import functional as F
    from torch.nn.utils.rnn import pad_sequence
    from safetensors.torch import save_file, load_file
    from virgo.slm.native_data import corpus

    if not 1 <= epochs <= 150:
        raise ValueError("Expected 1 to 150 epochs")
    started = perf_counter()
    torch.manual_seed(seed)
    torch.set_num_threads(4)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cuda":
        torch.set_float32_matmul_precision("high")
    training, held, digest = corpus(directory)
    vocab = Vocabulary.fit(training)
    width = 224
    model = network(len(vocab.words), width, revision=2).to(device)
    count = sum(p.numel() for p in model.parameters())
    version = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    root = directory / "models" / "virgo-native"
    active = NativeProvider(root)
    if not continue_version and active.health_check():
        current = active._version()
        previous = active._verified(current)
        if previous.get("revision") == 2:
            # Always replay all approved pairs from the most recent clean base.
            # A removed correction cannot silently survive in the next model.
            continue_version = (previous.get("clean_base_version") if previous.get("correction_count")
                                else current.name)
    if continue_version:
        if not continue_version.isalnum() or len(continue_version) > 60:
            raise ValueError("Invalid continuation version")
        base = root / "versions" / continue_version
        manifest = json.loads((base / "report.json").read_text(encoding="utf8"))
        if (manifest.get("revision") != 2 or manifest.get("model") != NAME
                or manifest.get("correction_count") or any(
                    checksum(base / file) != manifest["sha256"][file] for file in ("vocab.json", "model.safetensors")
                )):
            raise ValueError("Incompatible base checkpoint")
        weights = load_file(str(base / "model.safetensors"))
        old = Vocabulary(json.loads((base / "vocab.json").read_text(encoding="utf8")))
        common = [(i, vocab.index[word]) for i, word in enumerate(old.words) if word in vocab.index]
        src, dst = zip(*common)
        for key in ("words.weight", "classifier.weight", "classifier.bias"):
            expanded = model.state_dict()[key].detach().cpu().clone()
            expanded[list(dst)] = weights[key][list(src)]
            weights[key] = expanded
        model.load_state_dict(weights)
        del weights
        epochs = min(epochs, 8)
    out = root / "versions" / version
    out.mkdir(parents=True)
    write(out / "vocab.json", vocab.words)
    write(out / "heldout.json", held)
    origin = "Repair run" if continue_version else "Random start"
    progress(f"{origin}: {count:,} parameters, {len(vocab.words)} tokens, {len(training)} train / {len(held)} held-out, {device}")

    def check_interruption():
        while pause is not None and pause.is_set() and not (cancel and cancel.is_set()):
            sleep(0.2)
        if cancel is not None and cancel.is_set():
            raise InterruptedError("Training cancelled. No change to active model.")

    def encode(rows):
        q = [torch.tensor(vocab.question(prompt)) for _, prompt, _ in rows]
        a = [torch.tensor([START] + vocab.encode(reply) + [END]) for _, _, reply in rows]
        return pad_sequence(q, batch_first=True).to(device), pad_sequence(a, batch_first=True).to(device)

    questions, answers = encode(training)
    test_q, test_a = encode(held)
    from virgo.slm.concepts import CONCEPTS
    # The general validation set contains unseen subjects. Evaluate new
    # phrasings of familiar subjects separately when choosing the epoch.
    familiar = [("concept", f"Please explain {term}.", reply)
                for term, _, _, reply, _ in CONCEPTS]
    familiar_q, familiar_a = encode(familiar)
    by_length = {
        int(a): (kind, q, a) for kind, q, a in training
        if kind == "coding" and q.startswith("Count the length of [") and a.isdecimal()
    }
    list_q, list_a = encode([by_length[i] for i in range(13)])

    def loss(q, a, smoothing=0.):
        logits = model(q, a[:, :-1])
        return F.cross_entropy(logits.flatten(0, 1), a[:, 1:].flatten(),
                               ignore_index=PAD, label_smoothing=smoothing)

    @torch.no_grad()
    def measure():
        model.eval()
        return float(loss(test_q, test_a))

    baseline = measure()
    lr = 0.00035 if continue_version else 0.0035
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=0.01)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, epochs, eta_min=lr/7)
    curve = []
    from virgo.slm.neural_eval import score
    # Pick the most capable candidate across the final epochs. Only validation
    # scores are used for selection, never the reference text for learning.
    top = None
    best = None
    corrections = [r for r in training if r[0] == "correction"]
    correction_ids = torch.tensor([i for i,r in enumerate(training) if r[0]=="correction"], device=device, dtype=torch.long)
    difficult = correction_ids
    for epoch in range(epochs):
        model.train()
        total = 0.
        mistakes = []
        ids_all = torch.cat([torch.arange(len(training), device=device), difficult, correction_ids.repeat(8)])
        for index, ids in enumerate(ids_all[torch.randperm(len(ids_all), device=device)].split(48)):
            check_interruption()
            q, a = questions[ids], answers[ids]
            optimizer.zero_grad(set_to_none=True)
            q = q[:, :int(q.ne(PAD).sum(1).max())]
            a = a[:, :int(a.ne(PAD).sum(1).max())]
            logits = model(q, a[:, :-1])
            target = a[:, 1:]
            current = F.cross_entropy(logits.flatten(0, 1), target.flatten(), ignore_index=PAD,
                                      label_smoothing=0.015)
            with torch.no_grad():
                missed = ((logits.argmax(-1) != target) & target.ne(PAD)).any(1)
                mistakes.append(ids[missed])
            # Short responses otherwise contribute almost nothing to a
            # token-weighted objective. Rehearse them throughout training.
            if index % 2 == 0:
                current = current + 0.14 * loss(list_q, list_a)
            current.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1., error_if_nonfinite=True)
            optimizer.step()
            total += float(current.detach()) * len(ids)
        # Replay only mistakes made on training samples. Validation examples
        # never contribute to a gradient or to this queue.
        errors = torch.cat(mistakes).unique()
        difficult = errors if len(errors) < len(training)//3 else correction_ids
        schedule.step()
        if continue_version or epoch == 0 or (epoch + 1) % 5 == 0 or epoch + 1 == epochs:
            value = measure()
            with torch.no_grad():
                familiar_loss = float(loss(familiar_q, familiar_a))
            combined = (value + familiar_loss) / 2
            curve.append(dict(epoch=epoch + 1, train=total / len(ids_all), heldout=value,
                              familiar=familiar_loss, train_mistakes=len(errors)))
            progress(f"Epoch {epoch+1}/{epochs} train {curve[-1]['train']:.3f} validation {value:.3f} familiar {familiar_loss:.3f} mistakes {len(errors)}")
            if continue_version or epoch + 1 >= min(20, epochs):
                stats = score(model, vocab, held, check_interruption)["summary"]
                ranks = stats["definition_matches"], stats["general_content_matches"]
                curve[-1].update(stats)
                progress(f"Checking decoder: {ranks[0]}/270 definitions, {ranks[1]}/39 general")
                confirmed = 0
                if corrections:
                    from virgo.slm.neural_eval import raw_outputs, exact
                    replies = raw_outputs(model, vocab, [q for _,q,_ in corrections], check_interruption)
                    confirmed = sum(exact(a,b) for (_,_,a),b in zip(corrections,replies))
                merit = (*ranks, confirmed, -len(errors), -combined)
                if best is None or merit > best:
                    best = merit
                    top = ({name: tensor.detach().cpu().clone() for name, tensor in model.state_dict().items()},
                           epoch+1, combined)
    model.load_state_dict(top[0])
    selected_epoch, combined = top[1:]
    value = measure()
    # Probe new list contents for every supported size, without the calculator.
    list_probes = [f"len({[113 - 8*j for j in range(n)]})" for n in range(13)]
    list_predictions = generate(model, vocab, list_probes, use_column=False)
    list_correct = sum(answer == str(i) for i, answer in enumerate(list_predictions))
    progress(f"After mixed practice: {list_correct}/13 list lengths, held-out {value:.3f}")

    # Train every one-digit column and carry combination, no multi-digit test
    # expressions or fixed evaluation prompts are used as training material.
    from virgo.slm.native import column_inputs
    digits = torch.cartesian_prod(torch.arange(10), torch.arange(10), torch.arange(2)).to(device)
    x = column_inputs(digits)
    y = digits.sum(1)
    head_opt = torch.optim.AdamW(model.column.parameters(), lr=0.03)
    for _ in range(120):
        check_interruption()
        head_opt.zero_grad(set_to_none=True)
        F.cross_entropy(model.column(x), y).backward()
        head_opt.step()
    column_correct = int((model.column(x).argmax(1) == y).sum())
    check_interruption()
    save_file({k: v.detach().cpu().contiguous() for k, v in model.state_dict().items()},
              str(out / "model.safetensors"))
    report = dict(model=NAME, version_id=version, source="native_continuation" if continue_version else "random_initialization",
                  clean_base_version=continue_version if corrections else version,
                  parent_version=continue_version, device=device,
                  parameter_count=count, seed=seed, epochs=epochs, dataset_hash=digest,
                  training_by_category=dict(Counter(kind for kind, _, _ in training)),
                  distinct_training_replies=len({a for _, _, a in training}),
                  addition_columns_correct=column_correct, familiar_examples=len(familiar),
                  revision=2, width=width, correction_count=len(corrections),
                  selected_epoch=selected_epoch, combined_validation_loss=combined,
                  list_lengths_correct=list_correct, list_predictions=list_predictions,
                  training_examples=len(training), evaluation_examples=len(held), curve=curve,
                  vocabulary_size=len(vocab.words), heldout_loss_before=baseline, heldout_loss_after=value,
                  elapsed_seconds=round(perf_counter()-started, 2), passed=False,
                  sha256={f:checksum(out / f) for f in ("model.safetensors", "vocab.json")})
    write(out / "report.json", report)
    return evaluate(out, model, vocab, training, held, report, check_interruption)


def evaluate(out, model, vocab, training, held, report, check_interruption):
    from virgo.slm.native_answers import answer
    from virgo.slm.neural_eval import exact, raw_outputs, score
    model.eval()
    cases = FIXED_EVALUATION_CASES
    prompts = [c["prompt"] for c in cases]
    raw = generate(model, vocab, prompts)
    report["decoder_only_outputs"] = dict(zip(
        (case["id"] for case in cases), generate(model, vocab, prompts, use_column=False)
    ))
    served = [answer(model, vocab, None, p) for p in prompts]
    report["raw_outputs"] = {c["id"]: a for c, a in zip(cases, raw)}
    report["raw_checks"] = evaluate_outputs(report["raw_outputs"])
    report["assistant_outputs"] = {c["id"]: a for c, (a, _) in zip(cases, served)}
    report["routes"] = {c["id"]: route for c, (_, route) in zip(cases, served)}
    report["assistant_checks"] = evaluate_outputs(report["assistant_outputs"])
    validation = score(model, vocab, held, check_interruption)
    report.update(validation["summary"])
    report["heldout_generations"] = {row["question"]: row["generated"] for row in validation["examples"]}
    write(out / "assistant-validation.json", validation)
    corrections = [(q,a) for kind,q,a in training if kind=="correction"]
    learned = raw_outputs(model, vocab, [q for q,_ in corrections], check_interruption)
    report["corrections_verified"] = sum(exact(a,p) for (_,a),p in zip(corrections, learned, strict=True))
    regressions = []
    active = NativeProvider(out.parent.parent)
    if active.health_check():
        previous = active._verified(active._version())
        for key in ("definition_matches", "general_content_matches"):
            if report[key] < previous.get(key, 0):
                regressions.append(f"{key} fell from {previous[key]} to {report[key]}.")
    if report["definition_matches"] != 270:
        regressions.append("Not all familiar definition checks passed.")
    if report["general_content_matches"] != len(held):
        regressions.append("General questions require further practice.")
    if report["corrections_verified"] != len(corrections):
        regressions.append("Some approved corrections could not be reproduced.")
    report["regressions"] = regressions
    check_interruption()
    report["passed"] = bool(
        not regressions and (report["heldout_loss_after"] < report["heldout_loss_before"]
                             or (report["parent_version"] and report["heldout_loss_after"] <= report["heldout_loss_before"] * 1.05))
        and report["addition_columns_correct"] == 200
        and report["list_lengths_correct"] == 13
        and report["raw_checks"]["passed_count"] == len(cases)
        and report["assistant_checks"]["passed_count"] == len(cases)
    )
    report["activated"] = report["passed"]
    write(out / "report.json", report)
    if report["passed"]:
        activate(out.parent.parent, out)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("../Database"))
    parser.add_argument("--epochs", type=int, default=32)
    parser.add_argument("--continue-version")
    args = parser.parse_args()
    result = train(args.data.resolve(), epochs=args.epochs, continue_version=args.continue_version)
    for key in ("version_id", "definition_matches", "general_content_matches", "raw_outputs", "assistant_outputs", "passed"):
        print(key, ascii(result[key]))
    if not result["passed"]:
        raise SystemExit(1)
