"""Series follow-ups: recaps of earlier episodes, recurring locations and series continuity rules."""

from copy import deepcopy

from foliocase.channel import series as series_module
from foliocase.channel.series import cast_prompt, episode_summary, lock_bible, register_release
from test_series import PILOT, SERIES_PROFILE, saved_series, series_entry, write


def released(number, premise, reveal=None):
    return {"episode_number": number, "episode_id": f"ep_{number}", "summary": premise,
            **({"resolution": reveal} if reveal else {}), "released_at": "2026-12-01T00:00:00+00:00"}


def test_later_episodes_get_a_short_recap_of_earlier_ones():
    series = saved_series()
    series["episodes"] = {str(n): released(n, f"Premise {n}", f"Reveal {n}" if n == 2 else None) for n in range(1, 6)}
    prompt = cast_prompt(series, {**SERIES_PROFILE, "episode_number": 5})
    assert "Previously in this series" in prompt
    assert "Episode 2: Premise 2 Resolved: Reveal 2" in prompt
    assert "Episode 1:" not in prompt  # only the three most recent earlier episodes
    assert "Episode 5:" not in prompt and "at most two short recap sentences" in prompt
    assert "Previously" not in cast_prompt(series, {**SERIES_PROFILE, "episode_number": 1})


def test_recurring_locations_and_rules_reach_the_writer_and_lock_the_bible():
    series = saved_series()
    bible = deepcopy(PILOT["outline"]["story_bible"])
    place = bible["world"]["locations"][0]
    series["locations"] = [{"id": place["id"], "name": "Series name", "visual_anchor": "Series anchor", "rules": ["Same lamp"]}]
    series["continuity_rules"] = ["Meera never removes her glasses"]
    prompt = cast_prompt(series, SERIES_PROFILE)
    assert "Series anchor" in prompt and "Meera never removes her glasses" in prompt
    locked = lock_bible(bible, series, SERIES_PROFILE)
    assert locked["world"]["locations"][0] == {**place, "name": "Series name", "visual_anchor": "Series anchor",
                                               "rules": ["Same lamp"]}
    assert locked["continuity_rules"][0] == "Meera never removes her glasses"
    assert len(locked["continuity_rules"]) <= series_module.MAX_SERIES_RULES
    assert bible["world"]["locations"][0] == place  # input left untouched


def test_release_seeds_locations_rules_and_a_recap_summary_without_overwriting():
    script = {"story_bible": deepcopy(PILOT["outline"]["story_bible"]), "characters": [], "youtube_title": "आखिरी चिट्ठी"}
    script["story_bible"]["continuity_rules"] = ["Letters always arrive at dawn"]
    episode = {"episode_id": "ep_two_p1", "script": script, "youtube_upload": {"youtube_video_id": "long-2"},
               "content_profile": {"series_id": "atharahwaan_musafir", "episode_number": 2}}
    series = saved_series()
    series["locations"] = [{"id": script["story_bible"]["world"]["locations"][0]["id"], "name": "Kept", "visual_anchor": "Kept"}]
    updated = register_release(series, episode, {})
    ids = [row["id"] for row in updated["locations"]]
    assert updated["locations"][0]["name"] == "Kept" and len(ids) == len(set(ids))
    assert len(ids) == len(script["story_bible"]["world"]["locations"])
    assert updated["continuity_rules"] == ["Letters always arrive at dawn"]
    assert updated["episodes"]["2"]["summary"] == " ".join(script["story_bible"]["premise"].split())
    assert updated["episodes"]["2"]["title"] == "आखिरी चिट्ठी"
    series["continuity_rules"] = ["Curated rule"]
    assert register_release(series, episode, {})["continuity_rules"] == ["Curated rule"]


def test_episode_summary_is_bounded():
    summary = episode_summary({"book_title": "T", "script": {"story_bible": {"premise": "p " * 500,
                                                                             "mystery": {"reveal": {"explanation": "x" * 900}}}}})
    assert len(summary["summary"]) <= 400 and len(summary["resolution"]) <= 300 and summary["title"] == "T"


def test_writer_prompt_carries_the_series_world():
    series = saved_series()
    series["continuity_rules"] = ["The postbox is always red"]
    series["episodes"]["1"]["summary"] = "Meera finds a letter from tomorrow."
    prompts = {}
    write(series_entry(), series, prompts=prompts)
    assert "The postbox is always red" in prompts["format_outline"]
    assert "Meera finds a letter from tomorrow." in prompts["format_outline"]


def test_shorts_playlist_is_opt_in_and_kept_apart_from_the_long_playlist():
    from unittest.mock import patch
    from foliocase.publishing import series_playlist
    from test_series import released, youtube_client

    profile = {**released()["content_profile"], "channel_name": "कहानी घर"}
    receipt = {"youtube_video_id": "long-2", "short_video_id": "short-2"}
    youtube = youtube_client()
    with patch.object(series_playlist, "load_series", return_value=saved_series()), \
            patch.object(series_playlist, "save_series"):
        assert series_playlist.add_to_series_playlist(youtube, None, receipt, profile, "ep_two_p1", cut="short") is None
    assert youtube.playlistItems().insert.call_count == 0 and "series_shorts_playlist" not in receipt

    enabled = {**saved_series(), "shorts_playlist": True}
    saved = {}
    youtube = youtube_client()
    with patch.object(series_playlist, "load_series", return_value=enabled), \
            patch.object(series_playlist, "save_series", side_effect=lambda _d, data: saved.update(data)):
        result = series_playlist.add_to_series_playlist(youtube, None, receipt, profile, "ep_two_p1", cut="short")
    assert result == {"playlist_id": "new-playlist", "status": "added", "position": 0}
    title = youtube.playlists().insert.call_args.kwargs["body"]["snippet"]["title"]
    assert title == "कहानी घर — अठारहवाँ मुसाफ़िर · Shorts"
    body = youtube.playlistItems().insert.call_args.kwargs["body"]["snippet"]
    assert body["resourceId"]["videoId"] == "short-2"
    assert saved["shorts_playlist_id"] == "new-playlist" and "playlist_id" not in saved or saved["playlist_id"] != "new-playlist"
    assert saved["episodes"]["2"]["shorts_playlist_status"] == "added"


def test_series_links_join_short_to_long_and_long_to_previous_episode():
    from unittest.mock import patch
    from foliocase.publishing import series_playlist
    from test_series import released

    profile = released()["content_profile"]
    metadata = {"title": "t", "description": "कहानी।"}
    short = series_playlist.with_series_links(metadata, None, profile, {"youtube_video_id": "long-2"}, "short")
    assert short["description"] == "कहानी।\n\nपूरा एपिसोड: https://youtu.be/long-2"
    assert metadata["description"] == "कहानी।"
    with patch.object(series_playlist, "load_series", return_value=saved_series()):
        long = series_playlist.with_series_links(metadata, None, profile, {}, "long")
    assert long["description"].endswith("पिछला एपिसोड: https://youtu.be/long-1")
    english = {**profile, "youtube_language": "en"}
    assert series_playlist.series_links(None, english, {"youtube_video_id": "x"}, "short") == "Full episode: https://youtu.be/x"
    assert series_playlist.with_series_links(metadata, None, {}, {"youtube_video_id": "x"}, "short") is metadata
    first = {**profile, "episode_number": 1}
    assert series_playlist.series_links(None, first, {}, "long") == ""
    with patch.object(series_playlist, "load_series", side_effect=RuntimeError("drive")):
        assert series_playlist.series_links(None, profile, {}, "long") == ""


def test_optional_portrait_approval_holds_later_episodes():
    from unittest.mock import patch
    from foliocase.channel.series import series_wait_reason, unapproved_portraits

    series = saved_series()
    series["episodes"]["1"]["released_at"] = "2026-12-01T00:00:00+00:00"
    assert unapproved_portraits(series) == []
    series["require_portrait_approval"] = True
    assert unapproved_portraits(series) == ["meera"]
    one = {"status": "published", "content_submission": {"story_profile": {"series_id": "atharahwaan_musafir", "episode_number": 1}}}
    two = {"status": "pending", "content_submission": {"story_profile": {"series_id": "atharahwaan_musafir", "episode_number": 2}}}
    with patch.object(series_module, "load_series", return_value=series):
        assert "portraits of meera" in series_wait_reason(None, two, [one, two])
        series["characters"]["meera"]["approved"] = True
        assert series_wait_reason(None, two, [one, two]) is None


def test_channel_can_link_every_short_to_its_long():
    from foliocase.publishing import series_playlist
    standalone = {"youtube_language": "hi"}
    assert series_playlist.series_links(None, standalone, {"youtube_video_id": "L"}, "short") == ""
    assert series_playlist.series_links(None, standalone, {"youtube_video_id": "L"}, "short",
                                        link_short=True) == "पूरा एपिसोड: https://youtu.be/L"
    assert series_playlist.series_links(None, standalone, {}, "long", link_short=True) == ""
    assert series_playlist.link_short_to_long({"content": {"link_short_to_long": True}})
    assert not series_playlist.link_short_to_long({})
