from virgo.application.conversation.identity import resolve_identity_response


def test_creator_identity_in_english_and_roman_hindi():
    for question in ("Who developed you?", "Tumhara developer kaun hai?", "Virgo ko kisne banaya?"):
        assert "Piyush Kumar Singh" in resolve_identity_response(question)


def test_unrelated_question_does_not_trigger_identity_response():
    assert resolve_identity_response("Python kaise seekhun?") is None
