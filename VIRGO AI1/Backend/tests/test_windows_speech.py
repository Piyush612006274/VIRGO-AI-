"""Local speech must stay in memory and use only the selected female voice."""

from concurrent.futures import ThreadPoolExecutor
import subprocess
import sys
from unittest.mock import Mock

import pytest

from virgo.capabilities.voice.identity import VoiceIdentityService
from virgo.providers.tts import TTSRequest, WindowsSpeechTTSProvider, sapi
from virgo.providers.tts.windows_speech_provider import (
    PowerShellWindowsSpeechBackend,
    _parse_pcm_wave,
)


def test_windows_speech_fallback_when_pywin32_missing(monkeypatch):
    monkeypatch.setattr(
        sapi.SapiWindowsSpeechBackend, "list_voices", Mock(side_effect=ImportError)
    )
    monkeypatch.setattr(
        PowerShellWindowsSpeechBackend,
        "list_voices",
        Mock(return_value=("Microsoft Zira Desktop",)),
    )
    provider = WindowsSpeechTTSProvider()
    provider.load()
    assert provider.list_voices() == ("Microsoft Zira Desktop",)


def test_native_speech_keeps_voice_markup_literal(monkeypatch):
    token = Mock(Id="heera")
    token.GetAttribute.return_value = "Female"
    speaker = Mock()
    speaker.Status.LastHResult = 0
    stream = Mock()
    stream.GetData.return_value = b"\x01\x00" * 200
    dispatch = {"SAPI.SpVoice": speaker, "SAPI.SpMemoryStream": stream}.__getitem__
    monkeypatch.setattr(sapi, "_tokens", lambda _: {"Microsoft Heera": token})
    render = sapi.SapiWindowsSpeechBackend._render
    text = '<voice gender="male">Hello</voice>'
    data = render(dispatch, text, "Microsoft Heera", 0, 3)
    assert _parse_pcm_wave(data)[1:] == (22050, 1, 200)
    assert speaker.AudioOutputStream is stream
    assert speaker.Speak.call_args.args[0] == text
    assert speaker.Speak.call_args.args[1] & 16  # SVSFIsNotXML
    with pytest.raises(ValueError, match="unavailable"):
        render(dispatch, text, "Microsoft David", 0, 3)
    assert speaker.Speak.call_count == 1
    speaker.WaitUntilDone.return_value = False
    with pytest.raises(subprocess.TimeoutExpired):
        render(dispatch, text, "Microsoft Heera", 0, 3)
    speaker.WaitUntilDone.assert_called_with(3000)
    assert speaker.Speak.call_args.args[1] & 2  # Purge on timeout.


@pytest.mark.skipif(sys.platform != "win32", reason="Windows speech only")
def test_real_onecore_voice_synthesizes_hinglish_on_worker():
    pytest.importorskip("pythoncom")
    with ThreadPoolExecutor(max_workers=1) as pool:
        provider = WindowsSpeechTTSProvider()
        if (
            "Microsoft Heera"
            not in pool.submit(sapi.SapiWindowsSpeechBackend().list_voices, 5).result()
        ):
            pytest.skip("Indian English voice not installed")
        pool.submit(provider.load).result()
        voice = VoiceIdentityService(provider).resolve().active.provider_voice_id
        assert voice == "Microsoft Heera"
        request = TTSRequest(
            voice=voice, text="Hi Piyush, main Virgo hoon. Aap kaise ho?"
        )
        audio = pool.submit(provider.synthesize, request).result()
        assert audio.voice == voice
        assert audio.audio_duration_seconds > 1 and any(audio.pcm_bytes)
