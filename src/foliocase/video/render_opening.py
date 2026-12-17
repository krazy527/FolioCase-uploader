"""Choose the Long opening seam and encode the bookend clips."""

import os

from foliocase.video.caption_timing import speech_sentences
from foliocase.drafting.episode_opening import HOOK_TARGET_SECONDS, hook_sentence_count, story_disclosure
from foliocase.video.media_tools import ffmpeg, media_duration
from foliocase.video.render_settings import FRAME_RATE, OUTRO_ACTION_HOLD, OUTRO_DURATION, OUTRO_VOICE_DELAY
from foliocase.audio.speech_audio import PCM_RATE


def phrase_break(text, duration, pauses, *, earliest, latest, target, first_only=False, sentence_boundary=None):
    sentences = speech_sentences(text)
    weights = [len(sentence.split()) for sentence in sentences]
    total = sum(weights)
    elapsed = 0
    candidates = []
    for boundary, weight in enumerate(weights[:-1], start=1):
        elapsed += weight
        if sentence_boundary is not None and boundary != sentence_boundary:
            continue
        estimate = duration * elapsed / total
        for start, end in pauses:
            midpoint = (start + end) / 2
            tolerance = min(.95 if first_only else 2.0, estimate * .24)
            if earliest <= midpoint <= latest and abs(estimate - midpoint) <= tolerance:
                penalty = abs(midpoint - target) * .45 if target is not None else 0
                candidates.append((abs(midpoint - estimate) + penalty, midpoint, boundary))
        if first_only:
            break
    if not candidates or (first_only and len(candidates) > 1):
        return None
    _, seconds, boundary = min(candidates)
    return seconds, " ".join(sentences[:boundary]), " ".join(sentences[boundary:])


def legacy_cold_open_break(scene, duration, pauses):
    count = scene.get("hook_sentence_count")
    marked_boundary = count if type(count) is int and count in (1, 2) else None
    return phrase_break(scene["narration"], duration, pauses, earliest=8, latest=12,
                        target=10, sentence_boundary=marked_boundary) if duration > 14 else None


def split_hook_clip(clip_path, seconds, duration, work_dir):
    before = os.path.join(work_dir, "hook_before_intro.mp4")
    after = os.path.join(work_dir, "hook_after_intro.mp4")
    # Cut on decoded frames and avoid reorder delay when the bumper is concatenated.
    encoding = ("-c:v", "libx264", "-threads:v", "2", "-bf", "0", "-preset", "veryfast", "-crf", "21",
                "-c:a", "aac", "-b:a", "160k", "-ar", str(PCM_RATE), "-ac", "2")
    ffmpeg("-i", clip_path, "-t", f"{seconds:.6f}", *encoding, before)
    ffmpeg("-ss", f"{seconds:.6f}", "-i", clip_path, "-t", f"{duration - seconds:.6f}", *encoding, after)
    return before, after


def voice_brand_outro(clip_path, voice_path, work_dir):
    voice_duration = media_duration(voice_path)
    clip_duration = media_duration(clip_path)
    duration = max(OUTRO_DURATION, clip_duration, OUTRO_VOICE_DELAY + voice_duration + OUTRO_ACTION_HOLD)
    target = os.path.join(work_dir, "outro_voiced.mp4")
    ffmpeg(
        "-i", clip_path, "-i", voice_path, "-filter_complex",
        f"[0:v]setpts={duration / clip_duration:.6f}*PTS,fps={FRAME_RATE},tpad=stop_mode=clone:stop_duration=0.5[v];"
        "[0:a]aformat=channel_layouts=stereo,volume=0.15,apad[brand];"
        f"[1:a]aformat=channel_layouts=stereo,adelay={round(OUTRO_VOICE_DELAY * 1000)}:all=1[voice];"
        "[brand][voice]amix=inputs=2:duration=first:normalize=0[a]",
        "-map", "[v]", "-map", "[a]", "-t", f"{duration:.6f}",
        "-c:v", "libx264", "-threads:v", "2", "-bf", "0", "-preset", "veryfast", "-crf", "22",
        "-c:a", "aac", "-b:a", "160k", "-ar", str(PCM_RATE), "-ac", "2", target,
    )
    return target


def planned_hook(scene, speech, *, planned, flexible=False):
    if not planned:
        result = legacy_cold_open_break(scene, speech.duration, speech.pauses)
        return (round(result[0] * FRAME_RATE), len(speech_sentences(result[1]))) if result else None
    index = hook_sentence_count(scene, speech.sentences, flexible=flexible)
    if index not in speech.starts:
        return None
    boundary = speech.starts[index]
    candidates = [(start, stop) for start, stop in speech.pauses if abs(stop - boundary) <= .10]
    start, end = min(candidates, key=lambda pair: abs(pair[1] - boundary), default=(boundary, boundary))
    if end - start < .12:
        return None
    seconds = (start + end) / 2
    earliest = 1.85 if flexible and story_disclosure(scene) else 0
    latest = speech.duration - .35
    if not flexible:
        earliest, latest = 3.5, min(HOOK_TARGET_SECONDS + 3, speech.duration - 1.5)
    if earliest <= seconds <= latest:
        frame = round(seconds * FRAME_RATE)
        if not any(left < frame / FRAME_RATE < right for _, left, right in speech.words):
            return frame, index
    return None
