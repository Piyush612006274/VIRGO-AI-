"""Local-only 135M causal SLM runtime for a pinned safetensors artifact."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from threading import Event, Thread
from typing import Iterator


@dataclass(frozen=True)
class GenerationConfig:
    temperature: float = 0.7
    top_k: int = 50
    top_p: float = 0.95
    repetition_penalty: float = 1.05
    max_new_tokens: int = 128
    min_new_tokens: int = 0
    system_instruction: str | None = None


class TransformersSLMRuntime:
    def __init__(self, artifact_dir: str | Path, *, device: str = "auto",
                 adapter_path: Path | None = None) -> None:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self.root = Path(artifact_dir).resolve(strict=True)
        manifest = json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))
        if manifest.get("backend") != "transformers" or not 100_000_000 <= manifest.get("parameter_count", 0) <= 500_000_000:
            raise ValueError("Expected a reviewed 100M-500M local SLM manifest")
        if device not in {"auto", "cpu", "cuda"}:
            raise ValueError("Unsupported SLM device")
        target = ("cuda" if torch.cuda.is_available() else "cpu") if device == "auto" else device
        if target == "cuda" and not torch.cuda.is_available():
            raise RuntimeError("CUDA was requested but is unavailable")
        torch.set_num_threads(min(4, max(1, os.cpu_count() or 1)))
        self.torch = torch
        self.device = target
        self.tokenizer = AutoTokenizer.from_pretrained(
            str(self.root), local_files_only=True, trust_remote_code=False,
        )
        self.model = AutoModelForCausalLM.from_pretrained(
            str(self.root), local_files_only=True, trust_remote_code=False,
            use_safetensors=True, dtype=torch.float32 if target == "cpu" else torch.float16,
        ).to(target)
        explicit_adapter = adapter_path is not None
        adapter_path = adapter_path if explicit_adapter else (
            Path(os.environ.get("VIRGO_DATA_DIRECTORY", str(self.root.parent.parent)))
            / "learning" / "conversation_adapter" / "adapter.safetensors"
        )
        if explicit_adapter and not adapter_path.is_file():
            raise FileNotFoundError("The requested local adapter does not exist")
        if adapter_path.is_file():
            from virgo.slm.self_build_sft import attach_lora, load_adapter

            adapters = attach_lora(self.model)
            load_adapter(adapters, adapter_path)
        self.model.eval()

    def health_check(self) -> bool:
        return self.model is not None and self.tokenizer is not None

    def _inputs(self, prompt, system_instruction=None):
        messages = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        messages.append({"role": "user", "content": prompt})
        input_ids = self.tokenizer.apply_chat_template(
            messages, tokenize=True,
            add_generation_prompt=True, return_tensors="pt",
        )[:, -2048:].to(self.device)
        return {"input_ids": input_ids,
                "attention_mask": self.torch.ones_like(input_ids)}

    def _options(self, generation: GenerationConfig):
        options = {
            "max_new_tokens": min(512, max(1, generation.max_new_tokens)),
            "repetition_penalty": generation.repetition_penalty,
            "pad_token_id": self.tokenizer.eos_token_id,
            "do_sample": generation.temperature > 0,
        }
        if options["do_sample"]:
            options.update(temperature=max(0.01, generation.temperature),
                           top_p=generation.top_p, top_k=generation.top_k)
        return options

    def generate(self, prompt: str, *, generation: GenerationConfig) -> str:
        inputs = self._inputs(prompt, generation.system_instruction)
        with self.torch.inference_mode():
            output = self.model.generate(**inputs, **self._options(generation))
        return self.tokenizer.decode(
            output[0][inputs["input_ids"].shape[-1]:], skip_special_tokens=True,
        ).strip()

    def stream(self, prompt: str, *, generation: GenerationConfig,
               cancellation: Event | None = None) -> Iterator[str]:
        from queue import Empty
        from transformers import StoppingCriteria, StoppingCriteriaList, TextIteratorStreamer

        stop = Event()
        upstream = cancellation

        class StopOnCancel(StoppingCriteria):
            def __call__(self, input_ids, scores, **kwargs):
                return stop.is_set() or (upstream is not None and upstream.is_set())

        streamer = TextIteratorStreamer(
            self.tokenizer, skip_prompt=True, skip_special_tokens=True, timeout=0.5,
        )
        errors = []

        def run_generation():
            try:
                with self.torch.inference_mode():
                    self.model.generate(
                        **self._inputs(prompt, generation.system_instruction), **self._options(generation),
                        streamer=streamer,
                        stopping_criteria=StoppingCriteriaList([StopOnCancel()]),
                    )
            except Exception as error:
                errors.append(error)

        worker = Thread(target=run_generation, daemon=True)
        worker.start()
        try:
            iterator = iter(streamer)
            while worker.is_alive() or not streamer.text_queue.empty():
                if upstream is not None and upstream.is_set():
                    break
                try:
                    chunk = next(iterator)
                except Empty:
                    continue
                except StopIteration:
                    break
                if chunk:
                    yield chunk
        finally:
            stop.set()
            worker.join(timeout=5)
        if errors:
            raise RuntimeError("Local SLM generation failed") from errors[0]
