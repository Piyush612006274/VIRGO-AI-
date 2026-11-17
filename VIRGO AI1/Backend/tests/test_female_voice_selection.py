from virgo.capabilities.voice.identity import VoiceIdentityService


class Voices:
    def list_voices(self):
        return ("Microsoft David", "Microsoft Heera", "Microsoft Zira")


def test_female_voice_is_default_even_when_previous_choice_was_male():
    service = VoiceIdentityService(Voices())
    assert service.resolve().active.provider_voice_id == "Microsoft Heera"
    previous = service.resolve("Microsoft David")
    assert previous.active.provider_voice_id == "Microsoft Heera"
    assert previous.fallback_used
    assert service.resolve("Microsoft Zira").active.provider_voice_id == "Microsoft Zira"
