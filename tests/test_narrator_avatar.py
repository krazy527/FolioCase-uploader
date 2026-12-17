import math
import unittest
import wave
from array import array
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageChops

from foliocase.video.narrator_avatar import (
    MOUTH_SHAPES, SAMPLE_RATE, Shot, add_gesture, avatar_frames, gesture_schedule, mouth_pose, posed_sprite,
    speech_energy,
)


class NarratorAvatarTests(unittest.TestCase):
    def test_expression_and_phonemes_do_not_move_the_portrait(self):
        size = (160, 158)
        frames = [Image.frombytes("RGBA", size, frame) for frame in avatar_frames(
            [Shot(.48, "female", "curious")], [0., .12, .30], ["A", "D", "F"], size=size,
        )]
        baseline, vowel, rounded = frames[0], frames[5], frames[9]
        self.assertIsNone(ImageChops.difference(baseline.getchannel("A"), vowel.getchannel("A")).getbbox())
        self.assertIsNone(ImageChops.difference(baseline.crop((0, 78, 160, 158)),
                                               rounded.crop((0, 78, 160, 158))).getbbox(alpha_only=False))
        self.assertIsNotNone(ImageChops.difference(baseline.crop((61, 64, 98, 73)),
                                                   vowel.crop((61, 64, 98, 73))).getbbox(alpha_only=False))

    def test_lips_close_when_the_visual_track_outlasts_the_audio(self):
        size = (160, 158)
        frames = [Image.frombytes("RGBA", size, frame) for frame in avatar_frames(
            [Shot(.6, "male", "calm")], [0.], ["D"], size=size, energy=[1.] * 4,
        )]
        rest = posed_sprite("male", size[1] - 10, MOUTH_SHAPES["X"], (0, 0), 1.)
        expected = Image.new("RGBA", size)
        expected.alpha_composite(rest, ((size[0] - rest.width) // 2, 10))
        self.assertIsNone(ImageChops.difference(expected, frames[-1]).getbbox(alpha_only=False))
        self.assertIsNotNone(ImageChops.difference(expected, frames[2]).getbbox(alpha_only=False))

    def test_mouth_shape_eases_into_vowel_and_stays_closed_during_silence(self):
        times, shapes = [.0, .2, .45], ["A", "D", "X"]
        self.assertEqual(mouth_pose(.1, times, shapes, 1.)[1], 0)
        self.assertLess(0, mouth_pose(.176, times, shapes, 1.)[1])
        self.assertLess(mouth_pose(.176, times, shapes, 1.)[1], mouth_pose(.23, times, shapes, 1.)[1])
        self.assertEqual(mouth_pose(.23, times, shapes, 0.), MOUTH_SHAPES["X"])

    def test_clean_audio_levels_distinguish_speech_from_a_hold(self):
        with TemporaryDirectory() as directory:
            audio = Path(directory, "voice.wav")
            half_second = SAMPLE_RATE // 2
            samples = array("h", [0]) * half_second
            samples.extend(round(6000 * math.sin(math.tau * i / 100)) for i in range(half_second))
            samples.extend(array("h", [0]) * half_second)
            with wave.open(str(audio), "wb") as writer:
                writer.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
                writer.writeframes(samples.tobytes())
            levels = speech_energy(audio, 25)
        self.assertEqual(levels[3], 0)
        self.assertGreater(levels[18], .8)
        self.assertEqual(levels[-3], 0)

    def test_gestures_are_spaced_out_and_exclude_holds(self):
        shots = [Shot(4, "male", "curious"), Shot(8, "male", "reflective", speaking=False),
                 Shot(11, "female", "reveal"), Shot(16, "female", "reflective")]
        gestures = gesture_schedule(shots)
        self.assertEqual([(avatar, kind) for _, _, avatar, kind in gestures],
                         [("male", "palm"), ("female", "think")])
        self.assertGreaterEqual(gestures[1][0] - gestures[0][0], 10)
        self.assertLessEqual(gestures[-1][1], 16)

    def test_gestures_use_matching_assets_without_touching_mouth_pixels(self):
        for avatar in ("male", "female"):
            rest = posed_sprite(avatar, 260, MOUTH_SHAPES["X"], (0, 0), 1.)
            mouth = (round(rest.width * .43), 79, round(rest.width * .58), 105)
            for gesture in ("palm", "think"):
                with self.subTest(avatar=avatar, gesture=gesture):
                    self.assertIs(add_gesture(rest, avatar, gesture, 0), rest)
                    raised = add_gesture(rest, avatar, gesture, .52)
                    self.assertIsNotNone(ImageChops.difference(rest, raised).getbbox(alpha_only=False))
                    self.assertIsNone(ImageChops.difference(rest.crop(mouth), raised.crop(mouth)).getbbox(alpha_only=False))
