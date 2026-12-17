"""Local, opt-in speaker profiles. Similarity is not authentication."""
import json
import os
from pathlib import Path
import numpy as np


class SpeakerProfiles:
    def __init__(self, data_directory):
        self.root = Path(data_directory)
        self.model = Path(os.environ.get('VIRGO_SPEAKER_MODEL_PATH', str(self.root / 'models' / 'speaker' / 'campplus.onnx')))
        self.path = self.root / 'voice_profiles' / 'profiles.json'
        self._extractor = None

    def _profiles(self):
        if not self.path.exists():
            return {}
        data = json.loads(self.path.read_text(encoding='utf-8'))
        if not isinstance(data, dict):
            raise ValueError('Voice profile store is invalid')
        return data

    def names(self):
        return sorted(self._profiles())

    def extract(self, chunks):
        if not chunks or not self.model.is_file():
            raise ValueError('Speaker model or recording is unavailable')
        first = chunks[0]
        if any(c.sample_rate != first.sample_rate or c.channels != first.channels or c.sample_format != 'int16' for c in chunks):
            raise ValueError('Speaker audio format changed')
        samples = np.frombuffer(b''.join(c.pcm_bytes for c in chunks), dtype='<i2').astype(np.float32) / 32768
        if first.channels > 1:
            samples = samples.reshape(-1, first.channels).mean(axis=1)
        if len(samples) / first.sample_rate < 2 or np.sqrt(np.mean(samples * samples)) < 0.005:
            raise ValueError('Speak clearly for at least two seconds for speaker identification')
        if self._extractor is None:
            import sherpa_onnx
            cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(self.model), num_threads=2, provider='cpu')
            if not cfg.validate():
                raise ValueError('Speaker model configuration is invalid')
            self._extractor = sherpa_onnx.SpeakerEmbeddingExtractor(cfg)
        stream = self._extractor.create_stream()
        stream.accept_waveform(first.sample_rate, samples)
        stream.input_finished()
        if not self._extractor.is_ready(stream):
            raise ValueError('Not enough speech for speaker identification')
        embedding = np.asarray(self._extractor.compute(stream), dtype=np.float32)
        norm = float(np.linalg.norm(embedding))
        if not np.isfinite(norm) or norm < 1e-8:
            raise ValueError('Could not extract speaker features')
        return (embedding / norm).tolist()

    def identify(self, embedding, threshold=0.65, margin=0.08):
        vector = np.asarray(embedding, dtype=np.float32)
        if vector.ndim != 1 or not vector.size or not np.isfinite(vector).all():
            raise ValueError('Invalid speaker features')
        norm = float(np.linalg.norm(vector))
        if not np.isfinite(norm) or norm < 1e-8:
            raise ValueError('Invalid speaker features')
        vector = vector / norm
        ranked = []
        for name, stored in self._profiles().items():
            try:
                other = np.asarray(stored, dtype=np.float32)
                other_norm = float(np.linalg.norm(other))
                if other.shape == vector.shape and np.isfinite(other).all() and np.isfinite(other_norm) and other_norm >= 1e-8:
                    ranked.append((float(np.dot(vector, other / other_norm)), name))
            except (TypeError, ValueError):
                continue
        ranked.sort(reverse=True)
        if not ranked or ranked[0][0] < threshold or (len(ranked) > 1 and ranked[0][0] - ranked[1][0] < margin):
            return None
        return ranked[0][1]

    def save(self, name, embedding):
        name = ' '.join(str(name).split())
        vector = np.asarray(embedding, dtype=np.float32)
        if not name or len(name) > 80 or vector.ndim != 1 or not vector.size or not np.isfinite(vector).all():
            raise ValueError('Invalid speaker name or voice profile')
        norm = float(np.linalg.norm(vector))
        if not np.isfinite(norm) or norm < 1e-8:
            raise ValueError('Invalid speaker name or voice profile')
        vector = vector / norm
        profiles = self._profiles()
        if name in profiles:
            raise ValueError('That name already has a voice profile; remove it first to re-enroll')
        profiles[name] = vector.tolist()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix('.tmp')
        temp.write_text(json.dumps(profiles), encoding='utf-8')
        os.replace(temp, self.path)

    def remove(self, name):
        profiles = self._profiles()
        if name not in profiles:
            return False
        del profiles[name]
        temp = self.path.with_suffix('.tmp')
        temp.write_text(json.dumps(profiles), encoding='utf-8')
        os.replace(temp, self.path)
        return True
