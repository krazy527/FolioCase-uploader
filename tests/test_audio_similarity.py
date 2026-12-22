from foliocase.publishing.audio_similarity import audio_repeats, audio_signature, recent_signatures


def effects(*rows):
    return [{"status": status, "kind": kind, "start_seconds": at} for kind, at, status in rows]


def test_signature_keeps_play_order_used_effects_and_the_opening():
    sig = audio_signature([{"filename": "Nocturne.mp3"}, {"filename": "Nocturne.mp3"}, {"source": "synth"}],
                          effects(("door_close", 40, "used"), ("glass_clink", 5, "used"), ("boom_impact", 8, "skipped")))
    assert sig == {"music": ["Nocturne.mp3", "synth"], "effects": ["glass_clink", "door_close"], "opening": ["glass_clink"]}


def test_repeats_are_reported_in_plain_language():
    mine = {"music": ["Nocturne.mp3"], "effects": ["a", "b", "c", "d"], "opening": ["a"]}
    recent = [("ep_9", {"music": ["Nocturne.mp3"], "effects": ["a", "b", "c"], "opening": ["a"]}),
              ("ep_8", {"music": ["Other.mp3"], "effects": ["x", "y", "z"], "opening": ["x"]})]
    kinds = {row["kind"]: row for row in audio_repeats(mine, recent)}
    assert set(kinds) == {"same_music", "same_opening_sounds", "similar_effects"}
    assert "ep_9" in kinds["same_music"]["detail"] and kinds["similar_effects"]["overlap"] == .75
    assert audio_repeats({"music": ["New.mp3"], "effects": ["q"], "opening": []}, recent) == []


def test_recent_signatures_come_from_history_newest_first():
    history = {"uploaded": [{"episode_id": "ep_1", "audio_signature": {"music": ["a"]}}, {"episode_id": "ep_2"},
                            {"episode_id": "ep_3", "audio_signature": {"music": ["b"]}},
                            {"episode_id": "ep_4", "audio_signature": {"music": ["c"]}}]}
    assert [row[0] for row in recent_signatures(history, "ep_4")] == ["ep_3", "ep_1"]
    assert recent_signatures({}, "x") == []
