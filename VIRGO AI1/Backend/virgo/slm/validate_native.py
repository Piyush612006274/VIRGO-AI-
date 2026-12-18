"""Re-evaluate the active checkpoint without assistant routing or example lookup."""
import argparse
import json
from pathlib import Path

from virgo.slm.native import NativeProvider
from virgo.slm.native_data import corpus, normal
from virgo.slm.neural_eval import definition_probes, score


def audit(directory):
    provider = NativeProvider(Path(directory) / "models" / "virgo-native")
    version = provider._version()
    model, vocab, _ = provider._load()
    if provider._version() != version:
        raise RuntimeError("The active checkpoint changed during validation. Run validation again.")
    report = json.loads((version / "report.json").read_text(encoding="utf8"))
    examples, held, digest = corpus(directory)
    if report["dataset_hash"] != digest:
        raise ValueError("The checkpoint and the installed dataset have different versions.")
    probes = list(definition_probes())
    known_prompts = {normal(q) for _, q, _ in examples}
    if any(normal(q) in known_prompts for q, _ in probes):
        raise ValueError("A definition probe also appears verbatim in training.")
    output = score(model, vocab, held)
    summary = output["summary"]
    summary.update(version=version.name, device="cpu", training_prompt_count=len(examples))
    known_tokens = {tuple(vocab.question(q)) for _, q, _ in examples}
    summary["definitions_seen_as_tokens"] = sum(tuple(vocab.question(q)) in known_tokens for q,_ in probes)
    summary["general_seen_as_tokens"] = sum(tuple(vocab.question(q)) in known_tokens for _,q,_ in held)
    (version / "decoder-validation.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf8",
    )
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("../Database"))
    print(json.dumps(audit(parser.parse_args().data.resolve()), indent=2))
