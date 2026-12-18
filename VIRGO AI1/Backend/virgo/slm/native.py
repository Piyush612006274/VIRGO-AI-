"""Virgo's own conditional language model. No model hub, pretrained tokenizer or adapters."""
from __future__ import annotations

import hashlib
import json
import os
import re
from contextlib import contextmanager
from pathlib import Path
from threading import RLock

from virgo.contracts.models import LLMResponse, LLMStreamChunk

NAME = "virgo-slm-native-v1"
PAD, START, END, UNKNOWN = range(4)
MAX_TOKENS = 96
SPECIAL = ["<pad>", "<answer>", "<end>", "<unknown>"]


def native_mode():
    """A missing checkpoint must never enable another provider implicitly."""
    return os.getenv("VIRGO_LLM_MODE", "").strip().casefold() != "legacy"


def join(tokens):
    text = " ".join(tokens)
    text = re.sub(r" +([.,?!:;%)\]}])", r"\1", text)
    text = re.sub(r"([(\[{]) +", r"\1", text)
    text = re.sub(r"(?<=\d) (?=\d)", "", text)
    text = re.sub(r"(?<=\w) ' (?=\w)", "'", text)
    text = re.sub(r"(\w+) \[:: - (\d+)\]", r"\1[::-1]", text)
    text = re.sub(r"\b(len|min|max|sum|sorted|print|bool) \(", r"\1(", text)
    return text.replace(" \n ", "\n").strip()


def tokenize(text):
    # Keep Indic vowel marks with their consonants and split numbers into digits.
    return re.findall(r"[\u0900-\u0963]+|[^\W\d_]+(?:'[^\W\d_]+)?|\d|\n|[^\s]", text)


def question_tokens(text):
    text = text.casefold()
    # Positional item tokens preserve list structure in an attention-pooled
    # encoder. Only abstract values when a list length is being requested.
    if re.search(r"\blen\s*\(|\blength\b|\bhow many (?:items|elements)\b", text):
        match = re.search(r"\[\s*(?:-?\d+(?:\s*,\s*-?\d+)*)?\s*\]", text)
        if match:
            return ["<list>"] + [f"<item{i}>" for i, _ in
                                  enumerate(re.findall(r"-?\d+", match[0]))]
    # Suppress presentation instructions that otherwise dominate a short query.
    text = re.sub(r"\b(?:roman hindi|english|hinglish) (?:mein|me)\b", "", text)
    text = re.sub(r"\b(?:ek|one|do|two) (?:sentence|line)s?(?: mein)?\b", "", text)
    aliases = {"pani": "paani", "kyon": "kyun", "kyo": "kyun", "jaruri": "zaroori",
               "zaruri": "zaroori", "zarurat": "zaroori", "important": "zaroori",
               "passwords": "password", "codes": "code", "otp": "code", "churaane": "chori"}
    words = [aliases.get(t, t) for t in tokenize(text) if t not in {
        "?", ".", ",", "!", "।", "mein", "se", "a", "the", "an", "please", "batao", "ki",
        "hai", "hain", "ka", "ko", "kya", "ke", "mujhe", "toh", "it", "is", "do",
    }]
    return words or tokenize(text)


def normalized_question(text):
    """Strip common framing while retaining the requested response language."""
    text = " ".join(text.casefold().strip(" ?.।!").split())
    if not re.search(r"\d|[\[\]()]", text):
        for lang, pattern in (
            ("en", r"(?:define|what is|explain|what does) (?:a |an )?(.+?)(?: in simple words| mean)?"),
            ("hi", r"(?:mujhe )?(.+?) (?:ka matlab kya hai|kya (?:hota |hoti )?hai|samjha do|ke baare mein batao|simple hindi mein samjhao)"),
            ("hi", r"(?:मुझे )?(.+?) (?:का मतलब क्या है|क्या है|समझाओ|के बारे में बताओ)"),
        ):
            match = re.fullmatch(pattern, text)
            if match and len(match[1].split()) <= 4:
                return [f"<definition-{lang}>", *tokenize(match[1])]
    return question_tokens(text)


class Vocabulary:
    def __init__(self, words):
        self.words = words
        self.index = {word: i for i, word in enumerate(words)}

    @classmethod
    def fit(cls, examples):
        words = set()
        for _, prompt, answer in examples:
            words.update(normalized_question(prompt))
            words.update(tokenize(answer))
        return cls(SPECIAL + sorted(words))

    def encode(self, text):
        return [self.index.get(word, UNKNOWN) for word in tokenize(text)[:MAX_TOKENS]] or [UNKNOWN]

    def question(self, text):
        prepare = normalized_question if "<definition-en>" in self.index else question_tokens
        return [self.index[w] for w in prepare(text) if w in self.index][:MAX_TOKENS] or [UNKNOWN]


def network(size, width=160, revision=1):
    import torch
    from torch import nn

    class VirgoLM(nn.Module):
        """Encode a question, then predict each reply token from its prefix."""
        def __init__(self):
            super().__init__()
            self.words = nn.Embedding(size, width, padding_idx=PAD)
            if revision >= 2:
                self.position = nn.Embedding(MAX_TOKENS, width)
                self.norm = nn.LayerNorm(width)
            self.query = nn.Sequential(nn.Linear(width, width), nn.Tanh(), nn.Linear(width, 1))
            self.context = nn.Linear(width, width)
            self.decoder = nn.GRU(width * 2, width, num_layers=2, batch_first=True)
            self.classifier = nn.Linear(width, size)
            self.column = nn.Sequential(nn.Linear(22, 96), nn.GELU(), nn.Linear(96, 20))

        def encode(self, questions):
            tokens = self.words(questions)
            if revision >= 2:
                # Preserve word order while keeping the encoder light on laptop GPUs.
                positions = torch.arange(questions.size(1), device=questions.device)
                tokens = tokens * (1 + 0.65 * self.position(positions).tanh())
            scores = self.query(tokens).squeeze(-1).masked_fill(questions == PAD, -1e4)
            if revision >= 2:
                scores = scores.clamp(max=2.0)
                weights = 0.5 * scores.softmax(-1)
                weights = weights + 0.5 * (questions != PAD) / (questions != PAD).sum(1, keepdim=True)
                summary = torch.bmm(weights.unsqueeze(1), tokens)
                return self.context(self.norm(summary)).tanh()
            summary = torch.bmm(scores.softmax(-1).unsqueeze(1), tokens)
            return self.context(summary).tanh()

        def decode(self, context, prefix, state=None):
            inputs = torch.cat([self.words(prefix), context.expand(-1, prefix.size(1), -1)], -1)
            hidden, state = self.decoder(inputs, state)
            return self.classifier(hidden), state

        def forward(self, questions, prefix):
            return self.decode(self.encode(questions), prefix)[0]

    return VirgoLM()


def column_inputs(digits):
    import torch
    from torch.nn.functional import one_hot
    return torch.cat((one_hot(digits[:, 0], 10), one_hot(digits[:, 1], 10),
                      one_hot(digits[:, 2], 2)), 1).float()


def predict_addition(model, text):
    """The learned decimal head predicts each digit and carry, right to left."""
    import torch
    match = re.fullmatch(
        r"(?i)\s*(?:(?:what is|calculate|add|sum of|kitna hai)\s+)?"
        r"([0-9]{1,12})\s*(?:\+|plus|and)\s*([0-9]{1,12})"
        r"(?:\s+kitna (?:hai|hoga))?[?.!]?(?:\s*(?:reply with (?:the |a )?number|just the answer|number only)\.?)?\s*",
        text,
    )
    if not match:
        return None
    left, right = match.groups()
    length = max(len(left), len(right))
    output = ""
    carry = 0
    with torch.inference_mode():
        for x, y in zip(left.zfill(length)[::-1], right.zfill(length)[::-1]):
            digits = torch.tensor([[int(x), int(y), carry]], device=next(model.parameters()).device)
            prediction = model.column(column_inputs(digits)).argmax(1).item()
            carry, digit = divmod(prediction, 10)
            output = str(digit) + output
    return (str(carry) + output).lstrip("0") or "0"


def generate(model, vocab, prompts, limit=64, cancellation=None, *, use_column=True, confidence=None):
    """Raw neural outputs. No example retrieval or computed answer keys."""
    import torch
    device = next(model.parameters()).device
    questions = torch.nn.utils.rnn.pad_sequence(
        [torch.tensor(vocab.question(q)) for q in prompts], batch_first=True
    ).to(device)
    with torch.inference_mode():
        context = model.encode(questions)
        prefix = questions.new_full((len(prompts), 1), START)
        state = None
        sequences = [[] for _ in prompts]
        finished = set()
        probabilities = []
        for _ in range(min(limit, MAX_TOKENS)):
            if cancellation is not None and cancellation.is_set():
                break
            logits, state = model.decode(context, prefix, state)
            prefix = logits.argmax(-1)
            if confidence is not None:
                probabilities.append(logits.log_softmax(-1).amax(-1).flatten())
            for i, token in enumerate(prefix.flatten().tolist()):
                if token == END:
                    finished.add(i)
                if i not in finished and token >= len(SPECIAL):
                    sequences[i].append(vocab.words[token])
            if len(finished) == len(prompts):
                break
        if confidence is not None and probabilities:
            scores = torch.stack(probabilities, 1)
            for i, tokens in enumerate(sequences):
                confidence.append(float(scores[i, :len(tokens)+1].mean().exp()) if i in finished else 0.)
    return [(predict_addition(model, prompt) if use_column else None) or join(seq)
            for prompt, seq in zip(prompts, sequences)]


def checksum(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


class NativeProvider:
    model_name = NAME
    provider_name = "virgo-native"

    def __init__(self, root):
        self.root = Path(root)
        self._lock = RLock()
        self._loaded = None
        self._healthy_files = None
        self._has_corrections = False

    def _version(self, pointer="active.txt"):
        version = (self.root / pointer).read_text(encoding="ascii").strip()
        if re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", version) is None:
            raise ValueError("Invalid Virgo checkpoint")
        return self.root / "versions" / version

    def _verified(self, version):
        report = json.loads((version / "report.json").read_text(encoding="utf8"))
        if not isinstance(report, dict) or not isinstance(report.get("sha256"), dict):
            raise ValueError("Invalid Virgo checkpoint report")
        files = {"model.safetensors", "vocab.json"}
        if report.get("revision", 1) == 1:
            files.add("examples.json")
        if (report["passed"] is not True or report["model"] != NAME
                or set(report["sha256"]) != files
                or not all(checksum(version / f) == report["sha256"][f] for f in files)):
            raise ValueError("Unverified Virgo checkpoint")
        return report

    @staticmethod
    def _file_state(version):
        files = [version / name for name in ("report.json", "vocab.json", "model.safetensors")]
        if (version / "examples.json").exists():
            files.append(version / "examples.json")
        return version, tuple((s.st_ino, s.st_size, s.st_mtime_ns) for s in (f.stat() for f in files))

    def list_models(self):
        # UI refreshes query health frequently. Hash unchanged weights just once
        # here, but always verify independently when loading them for inference.
        try:
            version = self._version()
            state = self._file_state(version)
            if not self._healthy_files or self._healthy_files[0] != state:
                report = self._verified(version)
                if self._file_state(version) != state:
                    return ()
                self._healthy_files = state, bool(report.get("correction_count"))
            return (NAME,)
        except (OSError, ValueError, KeyError, TypeError):
            self._healthy_files = None
        return ()

    def health_check(self):
        return bool(self.list_models())

    def _load(self):
        version = self._version()
        if not self._loaded or self._loaded[0] != version:
            import torch
            from safetensors.torch import load_file

            report = self._verified(version)
            vocab = Vocabulary(json.loads((version / "vocab.json").read_text(encoding="utf8")))
            model = network(len(vocab.words), report.get("width", 160), report.get("revision", 1))
            model.load_state_dict(load_file(str(version / "model.safetensors")))
            torch.set_num_threads(min(torch.get_num_threads(), 4))
            examples = None if report.get("revision", 1) >= 2 else json.loads(
                (version / "examples.json").read_text(encoding="utf8"))
            self._loaded = version, model.eval(), vocab, examples
            self._has_corrections = bool(report.get("correction_count"))
        return self._loaded[1:]

    def _answer(self, request, cancellation=None):
        if request.model != NAME:
            raise ValueError("Unknown Virgo model")
        from virgo.slm.dialogue import short_reply
        # Greetings and requests for clarification can be answered while a
        # different worker is warming the decoder, without waiting for its lock.
        if (reply := short_reply(request.prompt)) and self.health_check():
            verified = self._healthy_files
            if verified and not verified[1]:
                return reply
        from virgo.slm.native_answers import answer
        with self._lock:
            model, vocab, examples = self._load()
            return answer(model, vocab, examples, request.prompt, cancellation,
                          prefer_original=self._has_corrections)[0]

    def generate(self, request):
        return LLMResponse(text=self._answer(request), model=NAME, provider=self.provider_name,
                           completed=True, correlation_id=request.correlation_id)

    def stream(self, request, cancellation=None):
        if cancellation is not None and cancellation.is_set():
            return
        text = self._answer(request, cancellation)
        for part in re.findall(r"\S+\s*", text):
            if cancellation is not None and cancellation.is_set():
                return
            yield LLMStreamChunk(text_delta=part, done=False, model=NAME,
                                 correlation_id=request.correlation_id)
        yield LLMStreamChunk(text_delta="", done=True, model=NAME, correlation_id=request.correlation_id)

    def close(self):
        with self._lock:
            self._loaded = None
            self._healthy_files = None


@contextmanager
def model_writer(root):
    """Serialize training and rollback across app and CLI, releasing on crashes."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".writer.lock").open("a+b") as handle:
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RuntimeError("Virgo is already training or switching models.") from error
        yield


def activate(root, version):
    """Called inside model_writer. Replace the active pointer only after checks."""
    root = Path(root)
    provider = NativeProvider(root)
    provider._verified(version)
    if provider.health_check():
        previous = provider._version()
        if previous == version:
            return
        tmp = root / "previous.tmp"
        tmp.write_text(previous.name, encoding="ascii")
        os.replace(tmp, root / "previous.txt")
    tmp = root / "active.tmp"
    tmp.write_text(version.name, encoding="ascii")
    os.replace(tmp, root / "active.txt")


def rollback(root):
    with model_writer(root):
        try:
            version = NativeProvider(root)._version("previous.txt")
            activate(root, version)
            return version.name
        except (KeyError, ValueError, TypeError, OSError) as error:
            raise ValueError("No verified previous checkpoint is available.") from error
