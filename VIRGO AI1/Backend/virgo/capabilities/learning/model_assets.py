"""Explicit, pinned downloads for optional local learning and generation models."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

EMBEDDER_REPO = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDER_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
SLM_REPO = "HuggingFaceTB/SmolLM2-135M-Instruct"
SLM_REVISION = "12fd25f77366fa6b3b4b768ec3050bf629380bac"
SLM_MODEL_NAME = "virgo-slm-smollm2-135m"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_models(models_root: Path) -> dict:
    """Download only pinned model files; no downloads occur during inference."""
    from huggingface_hub import hf_hub_download

    root = Path(models_root)
    embedder = root / "action-embedder"
    slm = root / "virgo-slm"
    embedder.mkdir(parents=True, exist_ok=True)
    slm.mkdir(parents=True, exist_ok=True)
    embedding_files = ("tokenizer.json", "onnx/model_quint8_avx2.onnx")
    slm_files = ("config.json", "generation_config.json", "model.safetensors",
                 "special_tokens_map.json", "tokenizer.json", "tokenizer_config.json")
    for filename in embedding_files:
        hf_hub_download(EMBEDDER_REPO, filename, revision=EMBEDDER_REVISION,
                        local_dir=embedder)
    for filename in slm_files:
        hf_hub_download(SLM_REPO, filename, revision=SLM_REVISION, local_dir=slm)
    embedder_manifest = {
        "backend": "onnxruntime", "source": EMBEDDER_REPO,
        "revision": EMBEDDER_REVISION, "license": "Apache-2.0",
        "model_file": "onnx/model_quint8_avx2.onnx",
        "sha256": {name: _sha256(embedder / name) for name in embedding_files},
    }
    slm_manifest = {
        "backend": "transformers", "model_name": SLM_MODEL_NAME,
        "base_model": SLM_REPO, "revision": SLM_REVISION,
        "parameter_count": 135_000_000, "trained_by_virgo": False,
        "license": "Apache-2.0",
        "sha256": {name: _sha256(slm / name) for name in slm_files},
    }
    (embedder / "manifest.json").write_text(json.dumps(embedder_manifest, indent=2), encoding="utf-8")
    (slm / "manifest.json").write_text(json.dumps(slm_manifest, indent=2), encoding="utf-8")
    return {"embedder": embedder_manifest, "slm": slm_manifest}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Download pinned optional Virgo local models")
    parser.add_argument("--models-root", type=Path, required=True)
    args = parser.parse_args()
    result = download_models(args.models_root)
    print(json.dumps({name: {"source": item.get("source", item.get("base_model")),
                            "revision": item["revision"]} for name, item in result.items()}, indent=2))
