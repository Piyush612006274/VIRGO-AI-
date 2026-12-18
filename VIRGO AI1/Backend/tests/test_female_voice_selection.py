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
    assert (
        service.resolve("Microsoft Zira").active.provider_voice_id == "Microsoft Zira"
    )


def test_male_only_inventory_does_not_enable_male_fallback():
    voices = Voices()
    voices.list_voices = lambda: ("Microsoft David",)
    selection = VoiceIdentityService(voices).resolve("Microsoft David")
    assert selection.active is None
    assert not selection.profiles


def test_verified_onecore_preference_survives_reload():
    voices = Voices()
    voices.female_voices_only = True
    voices.list_voices = lambda: (
        "Microsoft Hazel Desktop",
        "Microsoft Heera",
        "Other female voice",
    )
    service = VoiceIdentityService(voices)
    assert service.resolve().active.provider_voice_id == "Microsoft Heera"
    assert (
        service.resolve("Other female voice").active.provider_voice_id
        == "Other female voice"
    )
    assert (
        service.resolve("Removed voice").active.provider_voice_id == "Microsoft Heera"
    )
