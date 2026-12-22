"""Series continuity: episode numbers, locked recurring cast, canonical portraits and the series playlist.

Drive and YouTube are simulated. No model, provider or publishing request is made.
"""

from copy import deepcopy
import json
from pathlib import Path
from unittest.mock import Mock, patch

from googleapiclient.errors import HttpError
import pytest

from foliocase.artwork import artwork_assets
from foliocase.channel import series as series_module
from foliocase.channel.series import (
    appearance_sha256, attach_portraits, check_episode, empty_series, lock_bible, register_release,
)
from foliocase.channel.story_profile import validate_story_profile
from foliocase.drafting import draft_progress, format_draft
from foliocase.publishing import episode_release, series_playlist
from test_channel_portal import brand, submission

PILOT = json.loads(Path(__file__).with_name("fixtures").joinpath("story_pilot.json").read_text(encoding="utf-8"))
SERIES_PROFILE = {**PILOT["profile"], "series_id": "atharahwaan_musafir", "episode_number": 2,
                  "series_title": "अठारहवाँ मुसाफ़िर", "recurring_character_ids": ["meera", "kabir"]}


def saved_series():
    """The record left by a released Episode 1 in which Meera looked different from the pilot writer's draft."""
    data = empty_series("atharahwaan_musafir", "अठारहवाँ मुसाफ़िर")
    meera = {**PILOT["outline"]["story_bible"]["characters"][0], "appearance_lock": "Series face: round glasses, grey shawl"}
    kabir = PILOT["outline"]["story_bible"]["characters"][1]
    data["cast"] = [{key: meera[key] for key in ("id", "role", *series_module.IDENTITY_FIELDS) if key in meera},
                    {key: kabir[key] for key in ("id", "role", *series_module.IDENTITY_FIELDS) if key in kabir}]
    appearance = "Series face: round glasses, grey shawl. Usual wardrobe: Plain maroon cotton kurta at home"
    data["characters"] = {"meera": {"file_id": "meera-file", "image_file": "series/atharahwaan_musafir/characters/meera.jpg",
                                    "appearance_sha256": appearance_sha256(appearance), "source_episode": "ep_one_p1"}}
    data["episodes"] = {"1": {"episode_id": "ep_one_p1", "episode_number": 1, "youtube_video_id": "long-1",
                              "playlist_status": "added"}}
    return data


def series_entry(**profile):
    item = submission("original_story")
    item["content_submission"].pop("scenes")
    item["content_submission"].update(input_kind="brief", brief="दूसरी चिट्ठी",
                                      story_profile={**deepcopy(SERIES_PROFILE), **profile})
    return item


def write(entry, series, *, state=None, prompts=None):
    state = {"passes": {}} if state is None else state

    def run(stage, prompt, validator, **kwargs):
        if prompts is not None:
            prompts[stage] = prompt
        result = deepcopy(PILOT["outline"] if stage == "format_outline" else PILOT["script"])
        validator(result)
        return result

    with (patch.object(draft_progress.ScriptProgress, "run", side_effect=run),
          patch.object(draft_progress, "read_json", side_effect=lambda *_: deepcopy(state)),
          patch.object(draft_progress, "upsert_json", side_effect=lambda _s, _n, data, _f: state.update(deepcopy(data)))):
        return format_draft.format_draft(entry, brand(), Mock(), "folder", series=series)


@pytest.mark.parametrize("change,message", [
    ({"series_id": "", "recurring_character_ids": [], "series_title": ""}, "series ID"),
    ({"series_id": "", "recurring_character_ids": [], "episode_number": None, "series_title": "Title"}, "series ID"),
    ({"episode_number": 0}, "1 to 999"),
    ({"episode_number": "2"}, "1 to 999"),
    ({"series_title": "x" * 101}, "100 characters"),
])
def test_episode_numbers_and_titles_need_a_valid_series(change, message):
    profile = {key: value for key, value in {**SERIES_PROFILE, **change}.items() if value is not None}
    with pytest.raises(ValueError, match=message):
        validate_story_profile(profile, preset="original_story")
    valid = validate_story_profile(SERIES_PROFILE, preset="original_story")
    assert (valid["episode_number"], valid["series_title"]) == (2, "अठारहवाँ मुसाफ़िर")


def test_series_cast_locks_identity_but_keeps_episode_arcs():
    bible = deepcopy(PILOT["outline"]["story_bible"])
    from foliocase.drafting.story_bible import validate_bible
    normal = validate_bible(bible, scene_count=5, mystery=True)
    normal["characters"][0]["goal"] = "A new goal for Episode 2"
    locked = lock_bible(normal, saved_series(), validate_story_profile(SERIES_PROFILE, preset="original_story"))
    meera = locked["characters"][0]
    assert meera["appearance_lock"] == "Series face: round glasses, grey shawl" and meera["goal"] == "A new goal for Episode 2"
    assert (locked["series_id"], locked["episode_number"]) == ("atharahwaan_musafir", 2)
    with pytest.raises(ValueError, match="recurring series characters"):
        lock_bible(normal, saved_series(), {**SERIES_PROFILE, "recurring_character_ids": ["sameer"]})


def test_episode_two_reuses_the_locked_cast_portraits_and_pins_its_prompt():
    prompts, state = {}, {"passes": {}}
    script, profile, _ = write(series_entry(), saved_series(), state=state, prompts=prompts)
    assert "Episode 2 of the series अठारहवाँ मुसाफ़िर" in prompts["format_outline"]
    meera = next(row for row in script["characters"] if row["id"] == "meera")
    assert meera["appearance"].startswith("Series face: round glasses")
    assert meera["series_portrait"]["file_id"] == "meera-file"
    assert "series_portrait" not in next(row for row in script["characters"] if row["id"] == "kabir")
    assert profile["series_id"] == "atharahwaan_musafir" and profile["episode_number"] == 2
    assert script["story_bible"]["series_id"] == "atharahwaan_musafir"
    # A later release changes the live record, but a retry keeps the cast pinned at the first pass.
    changed = saved_series()
    changed["cast"][0]["appearance_lock"] = "Changed after another release"
    retry = {}
    again, *_ = write(series_entry(), changed, state=state, prompts=retry)
    assert retry["format_outline"] == prompts["format_outline"]
    assert next(row for row in again["characters"] if row["id"] == "meera")["appearance"].startswith("Series face")


def test_first_episode_without_a_series_record_still_requires_its_recurring_characters():
    script, profile, _ = write(series_entry(episode_number=1), None)
    assert profile["episode_number"] == 1 and not any("series_portrait" in row for row in script["characters"])
    with pytest.raises(ValueError, match="recurring series characters"):
        write(series_entry(recurring_character_ids=["sameer"]), None)


def test_an_episode_number_belongs_to_one_episode():
    check_episode(saved_series(), {"series_id": "atharahwaan_musafir", "episode_number": 1}, "ep_one_p1")
    check_episode(saved_series(), {"series_id": "atharahwaan_musafir", "episode_number": 2}, "ep_two_p1")
    with pytest.raises(ValueError, match="already ep_one_p1"):
        check_episode(saved_series(), {"series_id": "atharahwaan_musafir", "episode_number": 1}, "ep_other_p1")


def test_artwork_reuses_the_series_portrait_instead_of_generating_one():
    scene = {"scene_id": 1, "chapter": "Opening", "visual_prompt": "Meera opens a letter",
             "character_ids": ["meera", "kabir"], "visual_basis": "fictional_scene"}
    script = attach_portraits({"opening_mode": "fiction", "thumbnail_prompt": "A letter", "scenes": [scene],
                               "characters": [{"id": "meera", "appearance": "Series face: round glasses, grey shawl. "
                                               "Usual wardrobe: Plain maroon cotton kurta at home"},
                                              {"id": "kabir", "appearance": "A lean young man"}]}, saved_series())
    with patch.object(artwork_assets, "cloudflare_account", return_value=("url", {})), \
            patch.object(artwork_assets, "check_cloudflare_subscriptions"), \
            patch.object(artwork_assets, "list_files_in_folder", return_value={}), \
            patch.object(artwork_assets, "get_or_create_folder", return_value="portraits"), \
            patch.object(artwork_assets, "fetch_cloudflare_flux_image", return_value=b"picture") as generate, \
            patch.object(artwork_assets, "cloudflare_image_reference", side_effect=lambda _, file_id: file_id.encode()), \
            patch.object(artwork_assets, "upsert_bytes", return_value="new"), patch.object(artwork_assets, "upsert_json"):
        artwork_assets.upload_visuals(None, "folder", script, {}, "ep_two_p1", category="Fiction", include_short=False)
    portraits = [call for call in generate.call_args_list if "character reference portrait" in call.args[0]]
    assert len(portraits) == 1 and "lean young man" in portraits[0].args[0]
    assert dict(generate.call_args_list[-1].kwargs["references"])["meera"] == b"meera-file"
    assert script["characters"][0]["reference"] == {"image_file": "series/atharahwaan_musafir/characters/meera.jpg",
                                                    "series": True}


def released(episode_id="ep_two_p1", number=2):
    return {"episode_id": episode_id, "content_profile": {"series_id": "atharahwaan_musafir", "episode_number": number,
                                                          "series_title": "अठारहवाँ मुसाफ़िर"},
            "youtube_upload": {"youtube_video_id": f"long-{number}", "short_video_id": f"short-{number}"},
            "script": {"story_bible": {"characters": [
                {"id": "meera", "role": "protagonist", "name": "मीरा", "appearance_lock": "Different"},
                {"id": "sameer", "role": "ally", "name": "समीर", "age_band": "adult", "appearance_lock": "Tall, beard"}]},
                "characters": [{"id": "meera", "appearance": "Different", "reference": {"image_file": "character_references/ref_meera.jpg"}},
                               {"id": "sameer", "appearance": "Tall, beard", "reference": {"image_file": "character_references/ref_sameer.jpg"}}]}}


def test_release_adds_new_characters_and_never_overwrites_existing_ones():
    updated = register_release(saved_series(), released(), {"sameer": {"file_id": "sameer-copy", "image_file": "x"},
                                                            "meera": {"file_id": "should-not-win", "image_file": "y"}})
    assert updated["characters"]["meera"]["file_id"] == "meera-file"
    assert updated["characters"]["sameer"]["source_episode"] == "ep_two_p1"
    assert [row["id"] for row in updated["cast"]] == ["meera", "kabir", "sameer"]
    assert updated["cast"][0]["appearance_lock"] == "Series face: round glasses, grey shawl"
    assert updated["episodes"]["2"]["youtube_video_id"] == "long-2"


def test_promotion_copies_only_new_portraits_and_finalize_survives_its_failure():
    saved = {}
    with (patch.object(series_module, "load_series", return_value=saved_series()),
          patch.object(series_module, "series_folder", return_value="series-folder"),
          patch.object(series_module, "get_or_create_folder", return_value="characters"),
          patch.object(series_module, "find_folder", return_value="refs"),
          patch.object(series_module, "list_files_in_folder", side_effect=lambda _d, folder: {
              "characters": {}, "refs": {"ref_meera.jpg": "m", "ref_sameer.jpg": "s"}}[folder]),
          patch.object(series_module, "drive_call", return_value=b"jpeg") as download,
          patch.object(series_module, "upsert_bytes", return_value="sameer-copy") as upload,
          patch.object(series_module, "save_series", side_effect=lambda _d, data: saved.update(data))):
        series_module.promote_release(Mock(), released(), "episode-folder")
    assert download.call_count == 1 and upload.call_args.args[1] == "sameer.jpg"
    assert saved["characters"]["sameer"]["file_id"] == "sameer-copy"
    assert saved["characters"]["meera"]["file_id"] == "meera-file"
    with (patch.object(episode_release, "read_json", side_effect=[{"uploaded": []}, {"queue": []}]),
          patch.object(episode_release, "upsert_json"),
          patch.object(episode_release, "promote_release", side_effect=RuntimeError("drive")),
          patch.object(episode_release, "move_folder") as move):
        episode_release.finalize_episode(None, "state", {**released(), "book_id": "b", "book_title": "t",
                                                         "category": "Fiction"}, "folder", "buffer", "archive")
    move.assert_called_once()


def youtube_client(items=()):
    youtube = Mock()
    youtube.playlists().list().execute.return_value = {"items": list(items)}
    youtube.playlists().insert().execute.return_value = {"id": "new-playlist"}
    youtube.playlistItems().list().execute.return_value = {"items": []}
    return youtube


def test_series_playlist_orders_episodes_and_is_idempotent():
    saved = {}
    youtube = youtube_client([{"id": "existing", "snippet": {"title": "कहानी घर — अठारहवाँ मुसाफ़िर"}}])
    profile = {**released()["content_profile"], "channel_name": "कहानी घर"}
    receipt = {"youtube_video_id": "long-2"}
    with (patch.object(series_playlist, "load_series", return_value=saved_series()),
          patch.object(series_playlist, "save_series", side_effect=lambda _d, data: saved.update(data))):
        result = series_playlist.add_to_series_playlist(youtube, None, receipt, profile, "ep_two_p1")
        assert result == {"playlist_id": "existing", "status": "added", "position": 1}
        body = youtube.playlistItems().insert.call_args.kwargs["body"]["snippet"]
        assert (body["playlistId"], body["position"], body["resourceId"]["videoId"]) == ("existing", 1, "long-2")
        assert saved["episodes"]["2"]["playlist_status"] == "added" and saved["playlist_id"] == "existing"
        calls = youtube.playlistItems().insert.call_count
        series_playlist.add_to_series_playlist(youtube, None, receipt, profile, "ep_two_p1")
        assert youtube.playlistItems().insert.call_count == calls


def test_series_playlist_appends_when_positions_are_rejected_and_records_failures():
    youtube = youtube_client()
    rejected = HttpError(Mock(status=400), b"manual sort required")
    youtube.playlistItems().insert().execute.side_effect = [rejected, {}]
    receipt = {"youtube_video_id": "long-2"}
    with (patch.object(series_playlist, "load_series", return_value=saved_series()),
          patch.object(series_playlist, "save_series")):
        result = series_playlist.add_to_series_playlist(youtube, None, receipt, released()["content_profile"], "ep_two_p1")
    assert result["status"] == "added" and "position" not in result and result["playlist_id"] == "new-playlist"
    broken = youtube_client()
    broken.playlistItems().insert().execute.side_effect = HttpError(Mock(status=403), b"quota")
    failed = {"youtube_video_id": "long-2"}
    with (patch.object(series_playlist, "load_series", return_value=None),
          patch.object(series_playlist, "save_series")):
        series_playlist.add_to_series_playlist(broken, None, failed, released()["content_profile"], "ep_two_p1")
    assert failed["series_playlist"] == {"status": "failed", "reason": "HttpError"}


def test_m3_backfills_only_series_longs_not_yet_in_their_playlist():
    history = {"uploaded": [
        {"episode_id": "ep_book_p1", "youtube_video_id": "book"},
        {"episode_id": "ep_one_p1", "youtube_video_id": "long-1", "content_profile": released("ep_one_p1", 1)["content_profile"],
         "series_playlist": {"status": "added"}},
        {"episode_id": "ep_two_p1", "youtube_video_id": "long-2", "content_profile": released()["content_profile"],
         "series_playlist": {"status": "failed"}},
    ]}
    with patch.object(series_playlist, "add_to_series_playlist",
                      side_effect=lambda _y, _d, entry, *_, **__: entry.update(series_playlist={"status": "added"})
                      or entry["series_playlist"]) as add:
        assert series_playlist.backfill_series_playlists(Mock(), None, history) == 1
    assert add.call_count == 1 and add.call_args.args[2]["episode_id"] == "ep_two_p1"


def test_m3_never_writes_playlists_with_an_unverified_channel():
    from foliocase.pipeline import m3_autonomous_loop as m3

    class Stop(Exception):
        pass

    history = {"uploaded": [{"episode_id": "ep_two_p1", "youtube_video_id": "long-2"}]}
    for verify_error, expected in ((ValueError("wrong channel"), 0), (None, 1)):
        with (patch.object(m3, "get_drive_service"), patch.object(m3, "channel_drive_root", return_value="root"),
              patch.object(m3, "get_or_create_folder", side_effect=lambda _d, name, *_: name),
              patch.object(m3, "read_json", side_effect=lambda _d, name, _f: deepcopy(history) if name == "history.json" else {}),
              patch.object(m3, "get_youtube_service", return_value=Mock()),
              patch.object(m3, "verify_youtube_channel", side_effect=verify_error),
              patch.object(m3, "sync_youtube_statistics"), patch.object(m3, "sync_optional_youtube_analytics"),
              patch.object(m3, "backfill_series_promotions", return_value=0),
              patch.object(m3, "backfill_series_playlists", return_value=0) as backfill,
              patch.object(m3, "record_packaging_reach"), patch.object(m3, "category_audience", side_effect=Stop)):
            with pytest.raises(Stop):
                m3.main()
        assert backfill.call_count == expected


def test_playlist_insert_is_skipped_when_an_earlier_attempt_already_added_the_video():
    youtube = youtube_client([{"id": "existing", "snippet": {"title": "FolioCase — अठारहवाँ मुसाफ़िर"}}])
    youtube.playlistItems().list().execute.return_value = {"items": [{"id": "item"}]}
    receipt = {"youtube_video_id": "long-2"}
    with (patch.object(series_playlist, "load_series", return_value=saved_series()),
          patch.object(series_playlist, "save_series")):
        result = series_playlist.add_to_series_playlist(youtube, None, receipt, released()["content_profile"], "ep_two_p1")
    assert result == {"playlist_id": "existing", "status": "added"}
    youtube.playlistItems().insert.assert_not_called()
    # A Drive failure after a successful insert still records the insert, so M3 never repeats it.
    fresh = youtube_client()
    fresh.playlistItems().list().execute.return_value = {"items": []}
    receipt = {"youtube_video_id": "long-2"}
    with (patch.object(series_playlist, "load_series", return_value=saved_series()),
          patch.object(series_playlist, "save_series", side_effect=OSError("drive"))):
        series_playlist.add_to_series_playlist(fresh, None, receipt, released()["content_profile"], "ep_two_p1")
    assert receipt["series_playlist"]["status"] == "added"


def test_m3_promotes_released_episodes_whose_promotion_failed():
    history = {"uploaded": [
        {"episode_id": "ep_one_p1", "content_profile": {"series_id": "atharahwaan_musafir", "episode_number": 1}},
        {"episode_id": "ep_two_p1", "content_profile": {"series_id": "atharahwaan_musafir", "episode_number": 2}},
        {"episode_id": "ep_book_p1"}]}
    record = saved_series()
    record["episodes"]["1"]["released_at"] = "2026-12-20T00:00:00+00:00"
    with (patch.object(series_module, "load_series", return_value=record),
          patch.object(series_module, "find_folder", return_value="archived-two"),
          patch.object(series_module, "read_json", return_value=released()),
          patch.object(series_module, "promote_release", return_value=record) as promote):
        assert series_module.backfill_series_promotions(Mock(), "archive", history) == 1
    assert promote.call_args.args[2] == "archived-two"


def test_later_episodes_wait_for_earlier_releases_and_their_promotion():
    def queued(number, status="pending"):
        return {"status": status, "content_submission": {"story_profile": {"series_id": "atharahwaan_musafir",
                                                                            "episode_number": number}}}
    record = saved_series()
    with patch.object(series_module, "load_series", return_value=record):
        assert "Episode 1" in series_module.series_wait_reason(None, queued(2), [queued(1), queued(2)])
        assert "promoted" in series_module.series_wait_reason(None, queued(2), [queued(1, "published"), queued(2)])
        record["episodes"]["1"]["released_at"] = "2026-12-20T00:00:00+00:00"
        assert series_module.series_wait_reason(None, queued(2), [queued(1, "published"), queued(2)]) is None
        assert series_module.series_wait_reason(None, queued(1), [queued(1), queued(2)]) is None
        assert series_module.series_wait_reason(None, queued(3), [queued(3)]) is None
