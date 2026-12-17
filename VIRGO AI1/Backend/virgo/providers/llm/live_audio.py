"""Negotiate actual device formats and adapt 24 kHz playback."""

from contextlib import ExitStack, contextmanager
import math
import numpy as np
import sounddevice as sd


class PlaybackAdapter:
    def __init__(self, buffer, rate, channels, is_muted=None):
        self.buffer, self.rate, self.channels = buffer, rate, channels
        self.is_muted = is_muted or (lambda: False)
        self.samples = np.empty(0, dtype=np.float64)
        self.phase = 0.0
        self.generation = buffer.generation

    def __call__(self, out, frames, timestamp, status):
        if self.generation != self.buffer.generation:
            self.samples = np.empty(0, dtype=np.float64)
            self.phase = 0.0
            self.generation = self.buffer.generation
        ratio = 24000 / self.rate
        positions = self.phase + np.arange(frames) * ratio
        needed = max(
            math.ceil(positions[-1]) + 1, math.floor(self.phase + frames * ratio) + 1
        )
        missing = needed - len(self.samples)
        if missing > 0:
            new = np.frombuffer(self.buffer.read(missing * 2), dtype="<i2")
            self.samples = np.concatenate((self.samples, new))
        result = np.interp(positions, np.arange(len(self.samples)), self.samples)
        end = self.phase + frames * ratio
        consumed = math.floor(end)
        self.samples = self.samples[consumed:]
        self.phase = end - consumed
        pcm = np.clip(np.rint(result), -32768, 32767).astype("<i2")
        if self.channels > 1:
            pcm = np.repeat(pcm[:, None], self.channels, axis=1)
        out[:] = b"\x00" * len(out) if self.is_muted() else pcm.tobytes()


def _candidates(preferred, direction):
    default = sd.default.device[0 if direction == "input" else 1]
    # Never switch silently to arbitrary recording/loopback devices.
    return list(
        dict.fromkeys(
            device
            for device in (preferred, default)
            if device is not None and device >= 0
        )
    )


def _open(stack, direction, preferred, callback_factory):
    errors = []
    for device in _candidates(preferred, direction):
        try:
            info = sd.query_devices(device, direction)
            native = int(info["default_samplerate"])
            desired = 16000 if direction == "input" else 24000
            for rate in dict.fromkeys((desired, native)):
                for channels in dict.fromkeys(
                    (1, min(2, info["max_" + direction + "_channels"]))
                ):
                    if channels < 1:
                        continue
                    stream = None
                    try:
                        getattr(sd, "check_" + direction + "_settings")(
                            device=device,
                            samplerate=rate,
                            channels=channels,
                            dtype="int16",
                        )
                        stream_type = (
                            sd.RawInputStream
                            if direction == "input"
                            else sd.RawOutputStream
                        )
                        stream = stream_type(
                            device=device,
                            samplerate=rate,
                            channels=channels,
                            dtype="int16",
                            blocksize=max(1, rate // 50),
                            callback=callback_factory(rate, channels),
                        )
                        stack.enter_context(stream)
                        return {
                            "device": device,
                            "name": info["name"],
                            "rate": rate,
                            "channels": channels,
                        }
                    except (sd.PortAudioError, ValueError) as error:
                        if stream is not None:
                            stream.close()
                        errors.append(str(error))
        except (sd.PortAudioError, ValueError) as error:
            errors.append(str(error))
    detail = errors[-1] if errors else "No audio device is available"
    raise sd.PortAudioError(f"Cannot open {direction} device: {detail}")


@contextmanager
def open_audio(input_device, output_device, input_factory, output_factory):
    with ExitStack() as stack:
        incoming = _open(stack, "input", input_device, input_factory)
        outgoing = _open(stack, "output", output_device, output_factory)
        yield incoming, outgoing
