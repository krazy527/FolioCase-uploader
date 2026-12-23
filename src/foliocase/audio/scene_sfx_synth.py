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


# Each entry has a distinct sound source shape, timing and envelope. Room beds use longer sustains.
RECIPES.update({
    "horror_sting": (
        Layer(0, 1.14, 146.83, noise=.06, attack=.008, decay=2.1),
        Layer(.013, .87, 311.13, .70, noise=.08, attack=.009, decay=3.0),
        Layer(.018, .64, 415.30, .54, noise=.11, attack=.009, decay=3.6),
        Layer(.01, .46, 73.42, .58, noise=.14, cutoff=330, attack=.012, end_frequency=63),
    ),
    "ghost_whisper": (
        Layer(0, 1.3, 286, .31, noise=.73, cutoff=1320, attack=.18, end_frequency=221, decay=.91),
        Layer(.10, 1.07, 788, .58, noise=.82, cutoff=2500, attack=.22, end_frequency=1090, decay=1.2),
        Layer(.27, .84, 1430, .31, noise=.89, cutoff=3600, attack=.12, end_frequency=948),
    ),
    "ghost_growl": (
        Layer(0, 1.46, 88, noise=.27, cutoff=520, attack=.18, end_frequency=56, decay=.7),
        Layer(.07, 1.3, 176, .52, noise=.29, cutoff=740, attack=.17, end_frequency=122, decay=.95),
        Layer(.16, 1.04, 420, .40, noise=.61, cutoff=1150, attack=.24, end_frequency=296, decay=1.2),
    ),
    "door_latch": (Layer(.02, .07, 970, noise=.65), Layer(.12, .15, 420, .8, noise=.72)),
    "lock_click": (Layer(0, .07, 1660, noise=.45), Layer(.065, .09, 925, .65, noise=.56)),
    "knock_wood": tuple(Layer(t, .14, 206, gain, noise=.61, cutoff=940)
                        for t, gain in ((0, 1), (.25, .88), (.46, .72))),
    "door_creak": (Layer(0, .75, 240, noise=.31, attack=.15, end_frequency=480, decay=.8),
                   Layer(.18, .54, 573, .32, noise=.42, cutoff=1320, end_frequency=344)),
    "rolling_shutter": (Layer(0, .91, 97, noise=.96, cutoff=890, attack=.12, decay=.65),
                        Layer(.72, .28, 138, .85, noise=.41, end_frequency=67)),
    "chair_slide": (Layer(0, .47, 160, noise=.89, cutoff=740, attack=.06, decay=1),
                    Layer(.32, .21, 251, .45, noise=.88, cutoff=1340)),
    "cup_set_down": (Layer(0, .17, 690, noise=.32, end_frequency=625),
                     Layer(.02, .15, 1237, .43, noise=.18)),
    "glass_clink": (Layer(0, .26, 2440, noise=.04, decay=5),
                    Layer(.08, .22, 3253, .48, noise=.08, decay=6)),
    "teaspoon_stir": tuple(Layer(t, .10, 1770 + i * 190, .7 - i * .06, noise=.27)
                           for i, t in enumerate((.0, .12, .29, .37, .57))),
    "plate_set_down": (Layer(0, .19, 503, noise=.46), Layer(.055, .17, 1036, .45, noise=.25)),
    "utensil_drop": (Layer(0, .27, 1468, noise=.21), Layer(.14, .21, 2280, .66, noise=.24),
                     Layer(.25, .12, 1690, .31, noise=.28)),
    "water_pour": (Layer(0, 1.34, 165, noise=.97, cutoff=3300, attack=.18, decay=.83),
                   Layer(.33, .96, 352, .42, noise=.81, cutoff=690, end_frequency=478, decay=.54)),
    "tap_drip": tuple(Layer(t, .135, 560 + i * 126, noise=.25, end_frequency=950)
                      for i, t in enumerate((0, .44, .96))),
    "kettle_whistle": (Layer(0, 1.48, 780, noise=.14, attack=.64, end_frequency=1155, decay=.55),
                       Layer(.28, 1.05, 1575, .20, noise=.36, attack=.49, end_frequency=2321)),
    "food_sizzle": (Layer(0, 2.95, 154, noise=.999, cutoff=2900, attack=.19, decay=.14),),
    "zipper_pull": (Layer(0, .52, 312, noise=.91, cutoff=2100, attack=.04, decay=1.3),
                    Layer(.46, .09, 960, .51, noise=.35)),
    "bag_rustle": tuple(Layer(t, .23, 560, gain, noise=.996, cutoff=3470, attack=.085, decay=2.4)
                        for t, gain in ((0, 1), (.16, .73), (.43, .55))),
    "envelope_tear": (Layer(0, .38, 627, noise=.991, cutoff=4880, attack=.032, decay=1.12),
                      Layer(.21, .16, 430, .69, noise=.95, cutoff=2270)),
    "pencil_write": tuple(Layer(t, .22, 560, noise=.997, cutoff=1820, attack=.11, decay=.9)
                          for t in (0, .25, .59, .81)),
    "stamp_press": (Layer(0, .17, 136, noise=.72, cutoff=750), Layer(.11, .09, 411, .52, noise=.62)),
    "cash_drawer": (Layer(0, .31, 280, noise=.89, cutoff=1090, attack=.065),
                    Layer(.26, .20, 1490, .55, noise=.17), Layer(.45, .16, 863, .45, noise=.29)),
    "message_ping": (Layer(.0, .21, 1175, noise=.02, attack=.02), Layer(.12, .28, 1568, .69, noise=.02)),
    "scanner_beep": (Layer(0, .13, 1830, noise=.025), Layer(.16, .10, 2270, .68, noise=.035)),
    "bicycle_bell": (Layer(0, .31, 1660, noise=.035, decay=5), Layer(.18, .29, 2010, .7, noise=.08, decay=5)),
    "vehicle_pass": (Layer(0, 2.65, 196, noise=.82, cutoff=690, attack=1.01, end_frequency=93, decay=.54),),
    "distant_horn": (Layer(0, .46, 294, noise=.12, attack=.07, end_frequency=284, decay=1.75),
                     Layer(0, .45, 367, .57, noise=.19, attack=.055, end_frequency=350, decay=2.02)),
    "footsteps_gravel": tuple(Layer(i * .43, .23, 115 + i * 17, noise=.91, cutoff=2420)
                              for i in range(4)),
    "stairs_wood": tuple(Layer(i * .40, .27, 122 + i * 21, noise=.47, cutoff=820, end_frequency=96)
                         for i in range(4)),
    "room_tone": (Layer(0, 5, 75, noise=.996, cutoff=240, attack=.44, decay=.08),),
    "ceiling_fan": (Layer(0, 4.5, 63, noise=.44, cutoff=420, attack=.47, decay=.10),
                    Layer(0, 4.5, 127, .37, noise=.52, cutoff=270, attack=.47, decay=.14)),
    "street_bed": (Layer(0, 5.2, 106, noise=.982, cutoff=510, attack=.65, decay=.15),
                   Layer(.69, 3.51, 235, .41, noise=.63, cutoff=770, attack=1.2, end_frequency=94, decay=1.2)),
    "bird_call": tuple(Layer(t, .19, frequency, noise=.058, attack=.038, end_frequency=frequency * 1.20)
                       for t, frequency in ((0, 1910), (.23, 1610), (.48, 2090), (.68, 1690))),
})


# Hand claps, a bronze bell and a few crowd and water textures. Local, deterministic layers.
def _hands(at, pitch, gain, room):
    return tuple(
        Layer(at + echo + dt, length, freq*pitch, vol*gain*level, noise=noise,
              cutoff=cut, attack=.001, end_frequency=freq*pitch*.83, decay=decay)
        for echo,level in ((0,1),(.034,room),(.087,room*.47),(.149,room*.19))
        for dt,length,freq,vol,noise,cut,decay in (
            (0,.055,1300,.86,.98,6800,5),(.006,.071,870,.69,.93,4710,5),
            (.011,.091,640,.31,.65,2250,6),(.004,.095,392,.26,.52,1850,5),
            (.011,.256,940,.21,.997,3240,5.4),(.003,.082,1130,.18,.57,3900,6),
        )
    )


RECIPES.update({
    "double_clap": _hands(.01,1,.94,.12) + _hands(.345,.93,1,.12),
    "distant_clap": _hands(.01,.83,.82,.22),
    "hand_clap": _hands(.01,1.04,1,.17),
    "bronze_bell": (
        Layer(0,.44,105,.52,noise=.53,cutoff=1220,attack=.002,end_frequency=59,decay=6),
        Layer(0,.15,2040,.24,noise=.94,cutoff=4610,attack=.001,decay=6),
    ) + tuple(Layer(.012,3.95,freq,vol,noise=.002,attack=.011,decay=d)
              for freq,vol,d in ((73.42,.39,2.5),(146.83,.75,2.1),(147.54,.32,2.8),
                                 (175.24,.56,3.8),(221.73,.27,3.1),(293.7,.5,3.6),
                                 (295.1,.3,4),(389.43,.23,5),(453.3,.24,6.2),(632.2,.17,8),
                                 (958.31,.19,12),(1432,.09,15),(2115,.06,18))),
    "surf_wave": (Layer(0,3.9,68,.82,noise=.996,cutoff=270,attack=.89,decay=.72),
                   Layer(.23,3.45,285,.48,noise=.998,cutoff=1340,attack=.85,decay=1.8),
                   Layer(.76,2.82,963,.18,noise=.999,cutoff=5360,attack=.49,decay=2.2)),
    "rope_ladder": tuple(Layer(t,.19,310-i*19,.68+i*.08,noise=.52,cutoff=1120,
                                attack=.003,end_frequency=145-i*9,decay=4)
                         for i,t in enumerate((0,.184,.335,.47,.596,.71,.815))),
    "running_feet": tuple(Layer(.272*i+j*.069,.29,116+(i*13+j*19)%59,1/(j+1)**.56,
                              noise=.67,cutoff=684,attack=.006,end_frequency=74,decay=4)
                        for i in range(11) for j in range(4)),
    # A thin high tone after a climax impact, the "ears still ringing" moment.
    "ear_ring": (Layer(0, 2.6, 3900, .22, noise=0, attack=.25, decay=1.2),
                 Layer(.05, 2.4, 3912, .12, noise=0, attack=.3, decay=1.5)),
    "bowls_clink": tuple(Layer(t,.78,f*part,1/(i+2)**.32/part**.8,noise=.058,attack=.002,decay=4.6)
                          for i,(t,f) in enumerate(((0,491),(.13,580),(.32,440),(.39,594),(.46,702),
                                                   (.53,509),(.60,664),(.71,424),(.81,493),(.98,611)))
                          for part in (1,2.38,3.86)),
})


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
