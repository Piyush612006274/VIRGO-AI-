"""Read installed desktop and OneCore voices without changing system defaults."""

from contextlib import contextmanager
import io
import subprocess
import wave


_CATEGORIES = (
    r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech\Voices",
    r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices",
)
_ASYNC = 1
_PURGE = 2
_PLAIN_TEXT = 16  # Never let a model response switch voices via SAPI XML.
_PCM_22KHZ_16BIT_MONO = 22


@contextmanager
def _apartment():
    # Discovery and synthesis may run on different Qt workers. Never share
    # voice objects across threads or uninitialize a caller-owned apartment.
    import pythoncom
    from win32com.client.dynamic import Dispatch
    from winerror import RPC_E_CHANGED_MODE

    try:
        pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
    except pythoncom.com_error as exc:
        if exc.hresult != RPC_E_CHANGED_MODE:
            raise
        yield Dispatch
    else:
        try:
            yield Dispatch
        finally:
            pythoncom.CoUninitialize()


def _tokens(dispatch):
    import pythoncom

    voices = {}
    for path in _CATEGORIES:
        try:
            category = dispatch("SAPI.SpObjectTokenCategory")
            category.SetId(path, False)
            for token in category.EnumerateTokens("Gender=Female", ""):
                name = token.GetAttribute("Name")
                if token.GetAttribute("Gender") != "Female" or not name:
                    continue
                if name + " Desktop" not in voices:
                    voices.setdefault(name, token)
        except pythoncom.com_error:
            # A category may be absent on older Windows installations.
            continue
    return voices


class SapiWindowsSpeechBackend:
    """Render locally to memory, including Indian English OneCore voices."""

    def list_voices(self, timeout_seconds: float) -> tuple[str, ...]:
        with _apartment() as dispatch:
            return tuple(_tokens(dispatch))

    def synthesize_wav(
        self, text: str, voice: str, speaking_rate: int, timeout_seconds: float
    ) -> bytes:
        with _apartment() as dispatch:
            return self._render(dispatch, text, voice, speaking_rate, timeout_seconds)

    @staticmethod
    def _render(dispatch, text, voice, speaking_rate, timeout_seconds):
        token = _tokens(dispatch).get(voice)
        if token is None:
            raise ValueError("Requested female voice unavailable")
        speaker = dispatch("SAPI.SpVoice")
        stream = dispatch("SAPI.SpMemoryStream")
        stream.Format.Type = _PCM_22KHZ_16BIT_MONO
        speaker.AudioOutputStream = stream
        speaker.Voice = token
        if (
            speaker.Voice.Id != token.Id
            or speaker.Voice.GetAttribute("Gender") != "Female"
        ):
            raise ValueError("Windows selected a different voice")
        speaker.Rate = speaking_rate
        speaker.Speak(text, _ASYNC | _PLAIN_TEXT)
        if not speaker.WaitUntilDone(max(1, int(timeout_seconds * 1000))):
            speaker.Speak("", _ASYNC | _PLAIN_TEXT | _PURGE)
            raise subprocess.TimeoutExpired("Windows speech", timeout_seconds)
        if speaker.Status.LastHResult or stream.Format.Type != _PCM_22KHZ_16BIT_MONO:
            raise ValueError("Windows speech did not produce the requested PCM format")
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(22050)
            wav.writeframes(stream.GetData())
        return buffer.getvalue()
