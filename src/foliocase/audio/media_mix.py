"""Plan and assemble music, voice and effects."""

from dataclasses import dataclass
import os
from pathlib import Path
import random

from foliocase.audio.background_music import CatalogTrack, MusicProfile, music_rank
from foliocase.channel.categories import category_key
from foliocase.drafting import cinematic
from foliocase.video.media_tools import ffmpeg
from foliocase.audio.scene_sfx import AMBIENCE, sound_key
from foliocase.audio.soundtrack import HORROR_PIANO
from foliocase.audio.speech_audio import PCM_RATE


CINEMATIC_SFX_VERSION = 4
# Cached effects peak around -20 dBFS. Apply the lift here so existing WAVs
# and new recordings use the same gain, before the creator's percentage.
SFX_GAIN = 3.6  # Effects sit about 6-8 dB under the narration: heard clearly, never over the words.
LONG_EFFECT_BUDGETS = ((0, 0), (8 * 60, 35), (12 * 60, 55), (13 * 60, 80))
BED_DUCK_CAP = .70  # ordinary effect and mood dips never take the bed below 30%
STORY_DUCK_CAP = .97  # a story sound or climax may take it to near silence
STORY_DIP = .70  # quiet windows deeper than this are story-sound windows
CLIMAX_TAIL_SECONDS = 2.0
MEMORY_TAIL_SECONDS = .35
MEMORY_GAIN = .5  # about -6 dB: a remembered sound sits behind the present
EAR_RING = "ear_ring"
EAR_RING_DELAY, EAR_RING_SECONDS, EAR_RING_GAIN = .25, 2.6, 55


def long_cinematic_effect_limit(duration):
    """Scale the cinematic cue cap with the measured Long runtime."""
    for (start, lower), (end, upper) in zip(LONG_EFFECT_BUDGETS, LONG_EFFECT_BUDGETS[1:]):
        if duration <= end:
            fraction = (duration - start) / (end - start)
            return max(12, round(lower + (upper - lower) * fraction))
    return LONG_EFFECT_BUDGETS[-1][1]


def ambient_source(category, episode_id, mood="steady"):
    category = category.casefold()
    if any(word in category for word in ("fiction", "novel", "literature", "thriller", "mystery", "crime")):
        root, progression, minor, pad_gain = 55.0, (0, -4, -2, -5), True, .025
        bar = 7.2
    elif any(word in category for word in ("business", "finance", "entrepreneur", "invest", "econom", "wealth", "money")):
        root, progression, minor, pad_gain = 65.41, (0, 5, -3, -5), False, .018
        bar = 6.6
    else:
        root, progression, minor, pad_gain = 58.27, (0, -5, -3, -7), False, .016
        bar = 8.4
    if mood in {"tension", "investigative"}:
        progression, minor, bar = (0, -1, -4, -2), True, 5.8
    elif mood == "reflective":
        progression, bar, pad_gain = (0, 5, -2, -5), 10.0, .014
    elif mood == "momentum":
        progression, bar = (0, 5, 3, -2), 5.1
    rng = random.Random(f"FolioCase:{episode_id}")
    tuning = root * 2 ** (rng.randint(-2, 2) / 12)
    roots = [tuning * 2 ** (interval / 12) for interval in progression]
    step = bar / 3
    # Voice the four bass notes with a sparse root, fifth and third piano motif.
    chord = f"mod(floor(t/{bar}),4)"
    chord_freq = "+".join(f"{freq:.5f}*eq({chord},{idx})" for idx, freq in enumerate(roots))
    third = 2 ** ((3 if minor else 4) / 12)
    channels = []
    for side in (-1, 1):
        # Subtle stereo motion in the pad and a soft strike with fast-decaying piano overtones.
        channels.append(
            f"st(0,mod(t,{bar}));st(1,{chord_freq});"
            f"st(2,max(0,mod(ld(0),{step})-0.32));"
            f"st(3,ld(1)*4*if(lt(ld(0),{step}),1,if(lt(ld(0),{2 * step}),1.4983,{third:.5f})));"
            "st(4,2*PI*ld(3)*ld(2));"
            f"{.047 + side * .003:.3f}*min(1,ld(2)/0.025)*exp(-2.2*ld(2))"
            f"*min(1,({step}-mod(ld(0),{step}))/0.09)"
            "*(sin(ld(4))+0.28*exp(-2*ld(2))*sin(2.001*ld(4))+0.11*exp(-5*ld(2))*sin(3.015*ld(4)))"
            f"+{pad_gain}*sin(PI*ld(0)/{bar})^2*(0.8+0.2*sin(2*PI*0.09*t+{side * .6}))"
            f"*(sin(2*PI*ld(1)*ld(0))+0.42*sin(2*PI*ld(1)*{1.4983 + side * .003:.4f}*ld(0)))"
        )
    return f"aevalsrc='{'|'.join(channels)}':s={PCM_RATE}:c=stereo"


@dataclass(frozen=True)
class BackgroundMusic:
    path: str
    file_id: str
    volume: float
    credit: str = ""
    source: str = "library"
    filename: str = ""
    catalog: CatalogTrack | None = None


def music_metadata(track):
    if not track:
        return {"source": "synth"}
    return {"source": track.source, "filename": track.filename, "file_id": track.file_id,
            "volume": track.volume, "credit": track.credit}


def music_input(episode, bgm):
    if bgm and bgm.source in {"cinematic_synth", HORROR_PIANO}:
        return "-f", "lavfi", "-i", bgm.path
    if bgm:
        return "-stream_loop", "-1", "-i", bgm.path
    return "-f", "lavfi", "-i", ambient_source(category_key(episode["category"]), episode["episode_id"])


def ducked_mix(voice_input, music_label, duration, bgm, effects=(), quiet_windows=()):
    volume = bgm.volume if bgm else .82
    return (f"{music_filter(music_label, volume)}[music];"
            + ducked_music(voice_input, "[music]", duration, effects, quiet_windows))


def music_filter(label, volume):
    return (
        f"{label}aresample={PCM_RATE},aformat=channel_layouts=stereo,"
        "highpass=f=45,lowpass=f=9000,equalizer=f=2500:t=q:w=1.5:g=-3.5,"
        "acompressor=threshold=0.16:ratio=2:attack=20:release=280:makeup=1,"
        f"volume={volume}"
    )


def ducked_music(voice_input, music_label, duration, effects=(), quiet_windows=()):
    # Reduce the bed around effects and quiet reveals without changing the narration gain.
    extra_duck = ""
    reductions = [(effect[1], effect[2], .45) for effect in effects] + list(quiet_windows)
    if reductions:
        normal = [bed_envelope(*row) for row in reductions if row[2] <= STORY_DIP]
        story = [bed_envelope(*row, ramp_in=.6, ramp_out=.9) for row in reductions if row[2] > STORY_DIP]
        depth = f"min({BED_DUCK_CAP:.2f},{'+'.join(normal)})" if normal else "0"
        if story:
            depth = f"max({depth},min({STORY_DUCK_CAP:.2f},{'+'.join(story)}))"
        extra_duck = f",volume='if(isnan(t),1,1-{depth})':eval=frame"
    voice_branches = "[voice][key]"
    audio_inputs = "[voice][ducked]"
    sfx_bus = ""
    if effects:
        voice_branches += "[effect_key]"
        stems = "".join(f"[sfx{idx}]" for idx in range(len(effects)))
        sfx_bus = (
            f"{stems}amix=inputs={len(effects)}:duration=longest:normalize=0[effect_bus];"
            "[effect_bus][effect_key]sidechaincompress=threshold=0.20:ratio=1.5:"
            "attack=12:release=120:detection=rms,"
            "alimiter=limit=0.55:level=false:latency=true[effects_under_voice];"
        )
        audio_inputs += "[effects_under_voice]"
    return (
        f"{voice_input}asplit={3 if effects else 2}{voice_branches};"
        f"{music_label}afade=t=in:d=1.25,afade=t=out:st={max(0, duration-2):.3f}:d=2[bed];"
        f"[bed][key]sidechaincompress=threshold=0.035:ratio=8:attack=20:release=650:detection=rms{extra_duck}[ducked];"
        f"{sfx_bus}{audio_inputs}amix=inputs={3 if effects else 2}:duration=first:normalize=0,"
        f"alimiter=limit={0.84 if effects else 0.95}:level=false:latency=true[mix]"
    )


def bed_envelope(start, length, depth, *, ramp_in=.22, ramp_out=.35):
    return (f"{depth:.2f}*min(1,min(max(0,(t-({start - ramp_in:.3f}))/{ramp_in}),"
            f"max(0,({start + length + ramp_out:.3f}-t)/{ramp_out})))")


def music_sections(duration, chapter_starts):
    start = 0.0
    for end in chapter_starts:
        if end - start < 60 or duration - end < 30:
            continue
        yield end - start
        start = end
    yield duration - start


def music_playlist(duration, tracks, chapter_starts, chapter_music, *, category=""):
    if len(tracks) < 2:
        return [(duration, tracks[0] if tracks else None)]
    if not chapter_music or len(set(profile for _, profile in chapter_music)) == 1:
        return [(length, tracks[index % len(tracks)])
                for index, length in enumerate(music_sections(duration, chapter_starts))]
    current = tracks[0]
    start = 0.0
    playlist = []
    for boundary, profile in chapter_music:
        if boundary - start < 60 or duration - boundary < 30:
            continue
        target = min(
            (track for track in tracks if track.catalog),
            key=lambda track: (music_rank(track.catalog, profile, category), track != current),
            default=current,
        )
        if target == current:
            continue
        playlist.append((boundary - start, current))
        start, current = boundary, target
    return [*playlist, (duration - start, current)]


def cinematic_music_sections(sections, episode, tracks, cues, quiet_windows, *, limit=4):
    """Switch or lower the bed on measured beats, preserving catalog credits."""
    cue_count = 0
    profiles = {"tension": ("tension", 4), "investigative": ("investigative", 3),
                "reflective": ("reflective", 2), "momentum": ("momentum", 3)}
    category = episode.get("category", "")
    output, start = [], 0.0
    for length, current in sections:
        boundary, cursor = start + length, start
        candidates = [cue for cue in cues if cue["status"] == "planned" and start <= cue["start_seconds"] < boundary]
        for index, cue in enumerate(candidates):
            at, mood = cue["start_seconds"], cue["mood"]
            next_at = candidates[index + 1]["start_seconds"] if index + 1 < len(candidates) else boundary
            end = min(boundary, cue["end_seconds"], next_at, at + 12)
            if cue_count >= limit or end - at < 1.5 or at < cursor:
                cue.update(status="skipped", reason="music cue is crowded or beyond the episode budget")
                continue
            if mood == "quiet" or end - at < 4:
                quiet_windows.append((at, end - at, .48 if mood == "quiet" else .24))
                cue.update(status="bed_dip", end_seconds=round(end, 6))
                cue_count += 1
                continue
            if current and current.source in {"episode_override", "book_override", HORROR_PIANO}:
                cue.update(status="current_bed_matches", end_seconds=round(end, 6), asset=music_metadata(current))
                continue
            if .01 < at - cursor < 1.1 or .01 < boundary - end < 1.1:
                cue.update(status="skipped", reason="music cue overlaps a section crossfade")
                continue
            profile = MusicProfile(*profiles[mood])
            pool = [track for track in tracks if track.catalog and profile.mood in track.catalog.moods]
            target = min(pool, key=lambda track: music_rank(track.catalog, profile, category), default=None)
            if not target:
                target = BackgroundMusic(ambient_source(category, episode["episode_id"], mood), "", .72,
                                         source="cinematic_synth", filename=mood)
            if target == current:
                cue.update(status="current_bed_matches", end_seconds=round(end, 6), asset=music_metadata(target))
                continue
            if at > cursor:
                output.append((at - cursor, current))
            output.append((end - at, target))
            cue.update(status="crossfade", end_seconds=round(end, 6), asset=music_metadata(target))
            cue_count += 1
            cursor = end
        if boundary > cursor:
            output.append((boundary - cursor, current))
        start = boundary
    return output


def select_cinematic_effects(rows, cache, *, limit=12, occupied=(), horror_score=False):
    effects, used = [], []
    groups = {**dict.fromkeys(AMBIENCE, "ambience"), **dict.fromkeys(cinematic.ACCENTS, "impact")}
    ranks = {"story": -1, "reveal": 0, "action": 1, "ambience": 2}
    for row in sorted((row for row in rows if row["status"] == "planned"),
                      key=lambda row: (ranks[row["priority"]], row["start_seconds"])):
        start = row["start_seconds"]
        end = start + row["duration_seconds"]
        kind = "horror_sting" if horror_score and row["kind"] == "boom_impact" else row["kind"]
        group = "ambience" if row["priority"] == "ambience" else groups.get(kind, "foley")
        reason = None
        if len(used) >= limit:  # an ear ring rides with its climax and does not spend the budget
            reason = "episode effect budget reached"
        elif any(start < b and end > a for a, b in occupied):
            reason = "brand or chapter-transition audio occupies this beat"
        elif sum(start < b and end > a for a, b, _ in used) >= 3 or any(
            kind == group and start < b + .35 and end > a - .35 for a, b, kind in used
        ):
            reason = "another effect already occupies this layer"
        loaded = load_effect(cache, kind, row) if cache and reason is None else None
        if not loaded:
            row.update(status="skipped", reason=reason or custom_skip_reason(cache, kind, row) or "sound asset unavailable")
            continue
        path, available = loaded
        length = min(available, row["duration_seconds"])
        options = effect_options(row)
        effects.append(effect_entry(path, start, length, row.get("gain_percent", 100), options))
        used.append((start, start + length, group))
        if options.get("tail") and (ring := cache.get(EAR_RING)):
            # A climax leaves the listener's ears ringing for a moment after the impact.
            effects.append(effect_entry(ring[0], start + EAR_RING_DELAY, min(ring[1], EAR_RING_SECONDS), EAR_RING_GAIN))
            row["ear_ring"] = True
        if kind != row["kind"]:
            row.update(original_kind=row["kind"], kind=kind)
        row.update(status="used", asset=Path(path).name, duration_seconds=round(length, 6),
                   end_seconds=round(start + length, 6),
                   provenance=getattr(cache, "provenance", {}).get(sound_key(kind, row.get("prompt")), {}))
    return effects


def effect_options(row):
    """Mix treatment for a row: a climax keeps a reverb tail, an echo sounds like a memory."""
    climax = bool(row.get("room")) and row.get("moment") == "climax"
    return {**({"tail": True} if climax else {}), **({"memory": True} if row.get("echo") is True else {})}


def effect_entry(path, start, length, gain=100, options=None):
    if options:
        return (path, start, length, gain, options)
    return (path, start, length, gain) if gain != 100 else (path, start, length)


def load_effect(cache, kind, row):
    """Built-in cues load by kind; a described cue goes through the custom-sound waterfall."""
    if row.get("prompt") and hasattr(cache, "get_custom"):
        return cache.get_custom(kind, prompt=row["prompt"], source=row.get("source", "auto"),
                                duration_ms=row.get("sound_ms") or round(row["duration_seconds"] * 1000))
    return cache.get(kind)


def custom_skip_reason(cache, kind, row):
    if not row.get("prompt"):
        return None
    skipped = getattr(cache, "provenance", {}).get(sound_key(kind, row["prompt"]), {}).get("skipped")
    return f"custom sound unavailable ({skipped})" if skipped else None


def sound_effect_inputs(effects, first_input):
    inputs, filters = [], []
    for idx, effect in enumerate(effects):
        path, start, length = effect[:3]
        gain = effect[3] if len(effect) > 3 else 100
        options = effect[4] if len(effect) > 4 else {}
        volume = SFX_GAIN * gain / 100 * (MEMORY_GAIN if options.get("memory") else 1)
        inputs.extend(("-i", path))
        tail = CLIMAX_TAIL_SECONDS if options.get("tail") else MEMORY_TAIL_SECONDS if options.get("memory") else 0
        total = length + tail
        fade = min(.45, length / 3) if not tail else min(.9, total / 3)
        treatment = f",apad=pad_dur={tail:.3f}" if tail else ""  # pad first so each echo can ring out
        if options.get("memory"):
            treatment += ",lowpass=f=2200,aecho=0.8:0.6:90|210:0.35|0.22"
        if options.get("tail"):
            treatment += ",aecho=0.8:0.75:160|380:0.38|0.24"
        if tail:
            treatment += f",atrim=duration={total:.3f}"
        filters.append(
            f"[{first_input + idx}:a]aresample={PCM_RATE},aformat=channel_layouts=stereo,"
            f"highpass=f=55,lowpass=f=10000,volume={volume:.4f},"
            f"atrim=duration={length:.3f},afade=t=in:d=0.005{treatment},"
            f"afade=t=out:st={total - fade:.3f}:d={fade:.3f},adelay={round(start * 1000)}:all=1[sfx{idx}]"
        )
    return inputs, filters


def music_mix_graph(voice, first, sections, episode, duration, effects, quiet_windows, *, crossfade=1.5):
    if len(sections) == 1:
        _, bgm = sections[0]
        inputs = music_input(episode, bgm)
        graph = ducked_mix(voice, f"[{first}:a]", duration, bgm, effects, quiet_windows)
        credits = bgm.credit if bgm else ""
    else:
        inputs = []
        filters = []
        used_credits = {}
        for idx, (length, track) in enumerate(sections):
            if track and track.credit:
                used_credits[track.credit] = None
            inputs.extend(music_input(episode, track))
            length += crossfade if idx < len(sections) - 1 else 0
            filters.append(
                f"{music_filter(f'[{idx + first}:a]', track.volume if track else .82)},"
                f"atrim=duration={length:.6f},asetpts=PTS-STARTPTS[section{idx}]"
            )
            if idx > 0:
                previous = "section0" if idx == 1 else f"blend{idx - 1}"
                filters.append(f"[{previous}][section{idx}]acrossfade=d={crossfade}[blend{idx}]")
        filters.append(f"[blend{len(sections) - 1}]apad[music]")
        filters.append(ducked_music(voice, "[music]", duration, effects, quiet_windows))
        graph = ";".join(filters)
        credits = "\n\n".join(used_credits)
    return inputs, graph, credits


def assemble_long_video(clip_paths, episode, duration, out_path, tracks=(), chapter_starts=(), effects=(),
                        *, chapter_music=None, quiet_windows=(), music_report=None, mood_cues=(), normalize_picture=False):
    filelist = os.path.join(os.path.dirname(out_path), "long_concat.txt")
    Path(filelist).write_text("".join(f"file '{path}'\n" for path in clip_paths), encoding="utf-8")
    category = category_key(episode.get("category"))
    sections = music_playlist(duration, tracks, chapter_starts, chapter_music, category=category)
    quiet_windows = list(quiet_windows)
    if mood_cues:
        sections = cinematic_music_sections(sections, episode, tracks, mood_cues, quiet_windows)
    inputs, graph, credits = music_mix_graph("[0:a]", 1, sections, episode, duration, effects, quiet_windows,
                                              crossfade=.65 if mood_cues else 1.5)
    effect_inputs, effect_filters = sound_effect_inputs(effects, len(sections) + 1)
    if effects:
        graph = ";".join([*effect_filters, graph])
    video_encoding = ("-c:v", "copy")
    if normalize_picture or episode["script"].get("story_first"):
        # Re-encode the concatenated picture so a seek always has one consistent H.264 configuration.
        video_encoding = ("-c:v", "libx264", "-threads:v", "2", "-preset", "veryfast", "-crf", "22",
                          "-fps_mode", "passthrough")
    ffmpeg(
        "-f", "concat", "-safe", "0", "-i", filelist, *inputs, *effect_inputs,
        "-filter_complex", graph,
        "-map", "0:v", "-map", "[mix]", *video_encoding, "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart", out_path,
    )
    start = 0.0
    for length, track in sections:
        details = music_metadata(track)
        print(f"BGM long at {start:.1f}s: {details['source']} ({details.get('filename') or 'FFmpeg ambient synth'}).",
              flush=True)
        if music_report is not None:
            music_report.append({**details, "start_seconds": round(start, 3), "duration_seconds": round(length, 3)})
        start += length
    return credits
