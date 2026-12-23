"""PCM format, waveforms and voice filter settings."""

from array import array
import sys
import wave


PCM_RATE = 44100
VOICE_LEVELER = (
    "acompressor=threshold=0.125:ratio=2.2:attack=12:release=140:makeup=1.8,"
    "alimiter=limit=0.86:level=false:latency=true"
)
VOICE_MASTER = "highpass=f=65,equalizer=f=145:t=o:w=1.4:g=2.5,equalizer=f=3200:t=o:w=1:g=-3," + VOICE_LEVELER
ELEVENLABS_FLASH_MASTER = (
    "highpass=f=75,equalizer=f=155:t=o:w=1.3:g=-2,equalizer=f=3200:t=o:w=1:g=-2," + VOICE_LEVELER
)
ELEVENLABS_VOICE_MASTER = (
    "highpass=f=75,equalizer=f=155:t=o:w=1.3:g=-1.5,equalizer=f=3200:t=o:w=1:g=-2,"
    "acompressor=threshold=0.17:ratio=1.55:attack=18:release=180:makeup=1.20,"
    "alimiter=limit=0.86:level=false:latency=true"
)
GTTS_PITCH_RATE = 42600
GTTS_VOICE_MASTER = (
    "highpass=f=70,afftdn=nr=6:nf=-52:gs=4,"
    # The resample lowers pitch. The reciprocal tempo change keeps the original cadence.
    f"asetrate={GTTS_PITCH_RATE},aresample={PCM_RATE},atempo={PCM_RATE / GTTS_PITCH_RATE:.6f},"
    "equalizer=f=185:t=o:w=1.3:g=2.5,equalizer=f=3200:t=o:w=1.15:g=-3.5,"
    "deesser=i=0.22:m=0.35:f=0.5,treble=f=6500:t=q:w=0.7:g=-2,"
    "acompressor=threshold=0.13:ratio=2:attack=12:release=130:makeup=1.8,"
    "alimiter=limit=0.86:level=false:latency=true"
)


class InvalidSpeechError(ValueError):
    """The provider completed synthesis but returned unusable audio."""


def trim_speech_edges(data, *, report_trim=False):
    samples = array("h", data)
    if sys.byteorder != "little":
        samples.byteswap()
    # Leave a cushion around the voice so quiet consonants and breaths can carry through.
    margin = PCM_RATE * 25 // 1000
    start = next((i for i, sample in enumerate(samples) if abs(sample) > 24), None)
    if start is None:
        raise InvalidSpeechError("Silent speech")
    trailing = next(i for i, sample in enumerate(reversed(samples)) if abs(sample) > 24)
    leading_trim = max(0, start - margin)
    trailing_trim = max(0, trailing - margin)
    trimmed = data[2 * leading_trim:len(data) - 2 * trailing_trim]
    edges = (trimmed, start - leading_trim, trailing - trailing_trim)
    return (*edges, leading_trim) if report_trim else edges


# A pause this long after the last request is a story-sound hold on the scene's final word, so it is kept as
# trailing silence. Ordinary final pauses (at most 700 ms) are still dropped, as before.
TRAILING_HOLD_MS = 1000


def write_joined_voice(path, chunks):
    offsets = []
    position = 0
    with wave.open(str(path), "wb") as writer:
        writer.setparams((1, 2, PCM_RATE, 0, "NONE", "not compressed"))
        previous_pause = previous_trailing = 0
        for (frames, leading, trailing), pause in chunks:
            # Retained voice edges already cover part of the gap.
            silence = previous_pause - previous_trailing - leading
            if silence > 0:
                writer.writeframes(b"\0" * (2 * silence))
                position += silence
            offsets.append(position)
            # Fade the retained edge cushion without changing sample counts or caption offsets.
            fade_in = min(leading, PCM_RATE * 8 // 1000)
            fade_out = min(trailing, PCM_RATE * 8 // 1000)
            if fade_in or fade_out:
                samples = array("h", frames)
                if sys.byteorder != "little":
                    samples.byteswap()
                for index in range(fade_in):
                    samples[index] = round(samples[index] * index / fade_in)
                for index in range(fade_out):
                    samples[-1 - index] = round(samples[-1 - index] * index / fade_out)
                if sys.byteorder != "little":
                    samples.byteswap()
                frames = samples.tobytes()
            writer.writeframes(frames)
            position += len(frames) // 2
            previous_pause = PCM_RATE * pause // 1000
            previous_trailing = trailing
        if previous_pause >= PCM_RATE * TRAILING_HOLD_MS // 1000 and previous_pause > previous_trailing:
            silence = previous_pause - previous_trailing
            writer.writeframes(b"\0" * (2 * silence))
    return offsets


def read_voice_frames(wav, *, report_trim=False):
    with wave.open(str(wav), "rb") as audio:
        if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, PCM_RATE):
            raise InvalidSpeechError("Unexpected ElevenLabs PCM format")
        data = audio.readframes(audio.getnframes())
    if len(data) < PCM_RATE // 5:
        raise InvalidSpeechError("ElevenLabs returned empty speech")
    return trim_speech_edges(data, report_trim=report_trim)
