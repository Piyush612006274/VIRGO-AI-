"""Offline, quantized MiniLM sentence embeddings for reviewed action labels."""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class ONNXSentenceEmbedder:
    def __init__(self, root: str | Path) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.root = Path(root).resolve(strict=True)
        manifest = json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))
        if manifest.get("backend") != "onnxruntime":
            raise ValueError("Unsupported action embedder manifest")
        model = (self.root / manifest["model_file"]).resolve(strict=True)
        tokenizer_path = (self.root / "tokenizer.json").resolve(strict=True)
        if self.root not in model.parents or tokenizer_path.parent != self.root:
            raise ValueError("Action embedder paths escape the model directory")
        for relative, expected in manifest["sha256"].items():
            path = (self.root / relative).resolve(strict=True)
            if self.root not in path.parents or _sha256(path) != expected:
                raise ValueError("Action embedder file hash mismatch")
        self.model_sha256 = manifest["sha256"][manifest["model_file"]]
        self.tokenizer = Tokenizer.from_file(str(tokenizer_path))
        self.tokenizer.enable_truncation(max_length=128)
        self.tokenizer.enable_padding()
        self.session = ort.InferenceSession(str(model), providers=["CPUExecutionProvider"])

    def encode(self, texts: list[str]):
        import numpy as np

        if not texts:
            return np.empty((0, 384), dtype=np.float32)
        encodings = self.tokenizer.encode_batch(texts)
        values = {
            "input_ids": np.asarray([item.ids for item in encodings], dtype=np.int64),
            "attention_mask": np.asarray([item.attention_mask for item in encodings], dtype=np.int64),
            "token_type_ids": np.asarray([item.type_ids for item in encodings], dtype=np.int64),
        }
        inputs = {item.name: values[item.name] for item in self.session.get_inputs()}
        output = self.session.run(None, inputs)[0]
        if output.ndim == 3:
            mask = values["attention_mask"][..., None]
            output = (output * mask).sum(axis=1) / np.maximum(mask.sum(axis=1), 1)
        output = output.astype(np.float32)
        norms = np.linalg.norm(output, axis=1, keepdims=True)
        return output / np.maximum(norms, 1e-8)


@lru_cache(maxsize=2)
def load_embedder(root: str | Path) -> ONNXSentenceEmbedder:
    return ONNXSentenceEmbedder(root)
