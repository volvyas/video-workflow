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


def test_joy_and_fear_for_the_narrator():
    p = speech.pieces("[joy] We found it! [fear] But where did it go?")
    assert p[0].tone == "joy" and "pitch" in p[0].filter and p[0].gain_db > 0
    assert p[1].tone == "fear" and "vibrato" in p[1].filter and p[1].gain_db < 0
    assert speech.plain("[joy] We found it! [fear] But where?") == "We found it! But where?"


def test_sound_tags_are_never_spoken_or_shown():
    line = "[statics-1] Ten... nine... [pause 1] [beep 0.5] eight..."
    assert speech.plain(line) == "Ten... nine... eight..."
    assert speech.sound_tags(line) == [("statics-1", 0, 1.0), ("beep", 2, 0.5)]  # (name, words before it, volume)
    assert [p.text for p in speech.pieces(line)] == ["Ten...", "nine...", "eight..."]
    assert speech.sound_tags("[pause 1] [loud] Run!") == []  # delivery marks aren't sounds


def test_sad_mark_is_a_tone_not_a_sound():
    from shorts.media.speech import SOUND, TONES, pieces, plain

    line = "[sad] My Mary died on Route 9. [pause 1] Coming home from the dance."
    assert plain(line) == "My Mary died on Route 9. Coming home from the dance."
    assert not SOUND.search(line.replace("[pause 1]", ""))
    assert pieces(line, 0.3, 0.8)[0].tone == "sad" and "no smile" in TONES["sad"]


def test_joy_and_fear_are_editx_edits_of_the_plain_recording(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from shorts.config import AppSettings
    from shorts.media import ffmpeg
    from shorts.stages import voice

    class Tts:
        def synthesize(self, text, out, voice=None, style=None):
            styles.append(style)
            ffmpeg.run(["-f", "lavfi", "-i", "sine=f=300:d=0.5", "-ar", "24000", "-ac", "1", out])

    edits, styles = [], []
    monkeypatch.setattr(voice, "_edit", lambda ctx, path, text, edit: edits.append((text, edit)))
    ctx = SimpleNamespace(app=AppSettings())
    voice._record(ctx, Tts(), "And now... [joy] Meet the Mortons! [fear] It's here.", tmp_path / "l.wav", None)
    assert edits == [("Meet the Mortons!", speech.EDITS["joy"]), ("It's here.", speech.EDITS["fear"])]
    assert styles == [None, None, None]  # recorded plain: no joy/fear TTS settings
    assert speech.EDITS["joy"][2].format(text="Hi.") == "<chuckle> Hi."
    edits.clear()
    voice._record(SimpleNamespace(app=AppSettings(film_emotion_edit="none")), Tts(), "[joy] Hi there.",
                  tmp_path / "m.wav", None)
    assert edits == []  # FILM_EMOTION_EDIT=none: the old effects


def test_a_mark_carries_over_an_ellipsis():
    p = speech.pieces("His footprints stopped. [pause 1] [fear] And every January... the truck comes back. Then.")
    assert [(x.tone, x.carried) for x in p] == [("", False), ("fear", False), ("fear", True), ("", False)]
    p = speech.pieces("[joy] Hi... [loud] Run!")
    assert [(x.tone, x.carried) for x in p] == [("joy", False), ("loud", False)]


def test_editx_lines_are_checked_plain_then_edited(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from shorts.config import AppSettings
    from shorts.media import ffmpeg
    from shorts.stages import voice

    class Tts:
        def synthesize(self, text, out, voice=None, style=None):
            ffmpeg.run(["-f", "lavfi", "-i", "sine=f=300:d=0.5", "-ar", "24000", "-ac", "1", out])

    class Ear:
        def transcribe(self, audio):
            heard.append(len(edits))  # how many edits had been made when it listened
            return "And every January the truck comes back"

    edits, heard = [], []
    monkeypatch.setattr(voice, "_edit", lambda ctx, path, text, edit: edits.append(text))
    ctx = SimpleNamespace(app=AppSettings(), aligner=lambda: Ear())
    voice._spoken(ctx, Tts(), "[fear] And every January... the truck comes back.", tmp_path / "l.wav", None)
    assert heard == [0]  # checked before any whisper
    assert edits == ["And every January... the truck comes back."]  # the whole phrase whispered in one edit
    edits.clear()
    voice._spoken(ctx, Tts(), "[joy] Ha... we did it.", tmp_path / "m.wav", None)
    assert edits == ["Ha..."]  # one chuckle


def test_editx_is_told_the_sentence_without_ellipsis():
    from shorts.stages.voice import editx_text

    assert editx_text("And every January...") == "And every January"
    assert editx_text("Wait… listen... now.") == "Wait, listen, now."


def test_whisper_is_three_edit_passes():
    assert speech.EDITS["fear"][3] == 3 and speech.EDITS["joy"][3] == 1
