"""Select an episode soundtrack and describe the original horror piano bed."""

import os
import re

from foliocase.audio.speech_audio import PCM_RATE


HORROR_PIANO = "horror_piano"
MUSIC_OVERRIDE_ENV = "FOLIOCASE_BACKGROUND_MUSIC"


def music_override():
    return os.environ.get(MUSIC_OVERRIDE_ENV, "").strip()


def validate_music_choice(value):
    if isinstance(value, str):
        if value in ("", "auto", HORROR_PIANO) or re.fullmatch(r"file:[\w-]{10,200}", value, re.ASCII):
            return
        if len(value) <= 200 and value.casefold().endswith(".mp3") and not re.search(r"[\\/\x00-\x1f\x7f]", value):
            return
    raise ValueError("Background music must be auto, horror_piano, or an MP3 in the channel's Drive music library.")


def requested_music(episode):
    choice = music_override() or episode.get("background_music_choice", "")
    validate_music_choice(choice)
    return "" if choice == "auto" else choice


def horror_piano_source():
    notes = (
        (0.0, 146.83, .13), (3.8, 311.13, .10), (5.4, 293.66, .13),
        (10.3, 207.65, .09), (14.8, 415.30, .08), (16.0, 293.66, .11),
        (21.7, 155.56, .12), (25.3, 146.83, .13), (27.5, 311.13, .07),
        (32.0, 138.59, .11), (34.7, 293.66, .10),
    )
    phase = "mod(t,38)"
    channels = []
    for delay in (0, .022):
        terms = [f"st(9,.053*sin(2*PI*73.42*t)*(.75+.25*sin(2*PI*.10*t+{delay})))"]
        for at, hz, gain in notes:
            age = f"max(0,{phase}-{at + delay:.3f})"
            terms.append(f"st(0,{age});st(1,2*PI*{hz}*ld(0));"
                         f"st(9,ld(9)+{gain}*min(1,ld(0)/.012)*exp(-1.65*ld(0))*"
                         "(sin(ld(1))+.33*exp(-2*ld(0))*sin(2.002*ld(1))+.12*sin(3.01*ld(1))))")
        channels.append(";".join([*terms, "ld(9)"]))
    return f"aevalsrc='{'|'.join(channels)}':s={PCM_RATE}:c=stereo"
