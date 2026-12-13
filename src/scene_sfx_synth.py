"""Generate short, repeatable sound effects from oscillators and filtered noise."""

import math
import random
import sys
import wave
from array import array
from dataclasses import dataclass


SAMPLE_RATE = 24_000


@dataclass(frozen=True)
class Layer:
    start: float
    length: float
    frequency: float
    gain: float = 1.0
    noise: float = .5
    cutoff: float = 1_200
    attack: float = .006
    end_frequency: float | None = None
    decay: float = 4.5


RECIPES = {
    "phone_ring": tuple(Layer(start, .31, pitch, gain, noise=.05, attack=.025, decay=1.1)
                        for start in (0, .39, 1.02, 1.41)
                        for pitch, gain in ((622, .70), (932, .38), (1238, .19))),
    "keys_drop": tuple(Layer(start, .12, pitch, gain, noise=.22, cutoff=3100, end_frequency=pitch * .93)
                       for start, pitch, gain in ((0, 1230, 1), (.045, 2110, .5), (.14, 1443, .7), (.31, 980, .24))),
    "coins_clink": tuple(Layer(start, .24, pitch, gain, noise=.09, decay=6)
                         for start, pitch, gain in ((0, 2080, .7), (.065, 1720, 1), (.17, 2380, .45), (.40, 1930, .34))),
    "sewing_machine": tuple(Layer(i * .095, .10, 106 + (i % 3) * 10, .8, noise=.70, cutoff=960)
                            for i in range(19)),
    "reverse_cymbal": (
        Layer(0, 1.33, 460, noise=.91, cutoff=4150, attack=1.24, end_frequency=1700, decay=.22),
        Layer(.46, .87, 280, .46, noise=.78, cutoff=2150, attack=.79, end_frequency=470, decay=.17),
    ),
    "rain": (Layer(0, 3.4, 102, noise=.995, cutoff=1550, attack=.29, decay=.07),),
    "wind": (Layer(0, 3.9, 73, noise=.98, cutoff=310, attack=.72, end_frequency=58, decay=.35),),
    "whoosh_transition": (Layer(0, .7, 110, noise=.9, cutoff=650, attack=.31, end_frequency=235, decay=2),),
    "riser_tension": (
        Layer(0, 1.55, 85, noise=.35, cutoff=550, attack=1.2, end_frequency=235, decay=1.4),
        Layer(.3, 1.25, 131, .3, noise=.52, cutoff=850, attack=.93, end_frequency=355, decay=1.4),
    ),
    "boom_impact": (
        Layer(0, .68, 118, noise=.36, cutoff=430, end_frequency=55),
        Layer(.01, .22, 190, .45, noise=.82, cutoff=720),
    ),
    "paper_flip": (
        Layer(0, .23, 540, noise=.96, cutoff=3_300, attack=.06, decay=2.8),
        Layer(.12, .17, 470, .5, noise=.98, cutoff=2_400, attack=.025),
    ),
    "keyboard_typing": tuple(
        Layer(start, .074, freq, gain, noise=.7, cutoff=3_100)
        for start, freq, gain in ((0, 520, .85), (.13, 660, .6), (.22, 610, .7), (.39, 475, .9), (.48, 585, .7), (.69, 310, 1))
    ),
    "clock_tick": tuple(Layer(start, .074, freq, noise=.58, cutoff=2_000)
                        for start, freq in ((0, 770), (.64, 630), (1.28, 770))),
    "heartbeat_low": tuple(
        Layer(start, .24, 77, gain, noise=.14, cutoff=270, attack=.025, end_frequency=54)
        for start, gain in ((0, 1), (.17, .58), (.77, .9), (.94, .54), (1.54, .8), (1.71, .5))
    ),
    "camera_shutter": (
        Layer(0, .085, 1_160, noise=.76, cutoff=4_400),
        Layer(.064, .11, 720, .7, noise=.86, cutoff=2_600),
        Layer(.105, .16, 273, .27, noise=.48, cutoff=1_400, end_frequency=159),
    ),
    "phone_vibrate": (
        Layer(0, .33, 181, noise=.16, cutoff=690, attack=.036, end_frequency=194, decay=1.7),
        Layer(.49, .31, 183, .88, noise=.19, cutoff=650, attack=.036, end_frequency=192, decay=1.7),
    ),
    "door_close": (
        Layer(0, .22, 100, .24, noise=.77, cutoff=930, attack=.08),
        Layer(.2, .39, 147, noise=.37, cutoff=1_010, end_frequency=81),
        Layer(.235, .11, 670, .33, noise=.5, cutoff=3_100),
    ),
    "drawer_slide": (
        Layer(0, .58, 115, noise=.94, cutoff=490, attack=.12, end_frequency=160, decay=1.35),
        Layer(.51, .23, 216, .6, noise=.6, cutoff=1_650, end_frequency=128),
    ),
    "light_switch": (
        Layer(0, .045, 1_380, noise=.61, cutoff=3_250),
        Layer(.044, .085, 840, .7, noise=.59, cutoff=2_500),
    ),
    "page_rustle": (
        Layer(0, .42, 480, noise=.97, cutoff=3_350, attack=.12, decay=2.6),
        Layer(.31, .39, 540, .73, noise=.97, cutoff=2_700, attack=.11, decay=2.9),
        Layer(.58, .26, 590, .44, noise=.96, cutoff=3_100, attack=.05),
    ),
    "footsteps": tuple(
        Layer(start, .29, freq, gain, noise=.64, cutoff=680, attack=.014, end_frequency=80)
        for start, freq, gain in ((0, 136, .9), (.47, 158, 1), (.91, 143, .8))
    ),
}


def synthesize_effect(kind, path):
    layers = RECIPES[kind]
    frames = [0.0] * math.ceil(SAMPLE_RATE * (max(layer.start + layer.length for layer in layers) + .025))
    rng = random.Random(kind)
    for layer in layers:
        start = round(layer.start * SAMPLE_RATE)
        end_frequency = layer.end_frequency or layer.frequency
        noise_step = 1 - math.exp(-math.tau * layer.cutoff / SAMPLE_RATE)
        filtered = 0.0
        for offset in range(round(layer.length * SAMPLE_RATE)):
            t = offset / SAMPLE_RATE
            progress = t / layer.length
            filtered += noise_step * (rng.uniform(-1, 1) - filtered)
            phase = math.tau * t * (layer.frequency + .5 * (end_frequency - layer.frequency) * progress)
            tone = math.sin(phase)
            envelope = min(1, t / layer.attack, (layer.length - t) / .024) * math.exp(-layer.decay * progress)
            frames[start + offset] += layer.gain * envelope * ((1 - layer.noise) * tone + layer.noise * filtered)
    # Leave headroom for narration before the mix applies its own effect-bus attenuation.
    gain = 32767 * 10 ** (-20 / 20) / max(map(abs, frames))
    pcm = array("h", (round(value * gain) for value in frames))
    if sys.byteorder != "little":
        pcm.byteswap()
    with wave.open(str(path), "wb") as audio:
        audio.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        audio.writeframes(pcm.tobytes())
    return len(pcm) / SAMPLE_RATE
