"""Delivery marks: pauses and emotion in spoken lines."""

from shorts.media import speech


def test_plain_strips_marks():
    assert speech.plain("No one believed it... [pause 1.2] [loud] Fools! You need to be prepared.") == \
        "No one believed it... Fools! You need to be prepared."
    assert speech.plain("Run! [ PAUSE ] Now.") == "Run! Now."


def test_sentences_get_their_pauses():
    p = speech.pieces("No one believed it... Fools! You need to be prepared.", 0.35, 0.8)
    assert [x.text for x in p] == ["No one believed it...", "Fools!", "You need to be prepared."]
    assert [x.pause for x in p] == [0.8, 0.35, 0.0]  # nothing after the last: the scene gap follows


def test_marks_set_pause_and_delivery_of_the_next_sentence_only():
    p = speech.pieces("No one believed it... [pause 1.2] [loud] Fools! You need to be prepared.")
    assert p[0].pause == 1.2
    assert p[1].gain_db > 0 and p[1].tts["exaggeration"] > 0.5
    assert p[2].gain_db == 0 and p[2].tts == {}
    p = speech.pieces("[emotion 0.95] Oh no. [soft] Quiet now. [slow] Slowly. [pause]")
    assert p[0].tts == {"exaggeration": 0.95}
    assert p[1].gain_db < 0 and p[2].tts.get("cfg_weight", 1) < 0.5
    assert p[-1].pause == speech.DEFAULT_PAUSE  # an explicit pause at the end stays


def test_a_line_without_marks_is_one_piece_per_sentence():
    assert len(speech.pieces("Then it arrived.")) == 1
