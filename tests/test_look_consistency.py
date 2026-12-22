from PIL import Image, ImageDraw

from foliocase.artwork.image_similarity import look_consistency, single_character_assets


def frame(path, coat, background="#203040"):
    picture = Image.new("RGB", (640, 360), background)
    ImageDraw.Draw(picture).rectangle((230, 80, 410, 330), fill=coat)
    picture.save(path, quality=92)


def test_a_frame_whose_look_departs_from_the_character_is_sent_to_a_human(tmp_path):
    for name in ("a.jpg", "b.jpg", "c.jpg"):
        frame(tmp_path / name, "#8a1c1c")
    frame(tmp_path / "d.jpg", "#1c8a3a", background="#e0e0e0")
    scenes = [{"scene_id": n, "character_ids": ["meera"]} for n in range(1, 5)]
    scenes.append({"scene_id": 5, "character_ids": ["meera", "kabir"]})
    shots = [{"scene_id": n, "asset": name} for n, name in enumerate(["a.jpg", "b.jpg", "c.jpg", "d.jpg"], 1)]
    shots.append({"scene_id": 5, "asset": "group.jpg"})
    result = look_consistency(tmp_path, shots, scenes)
    assert result["checked_characters"] == 1
    assert [(row["character_id"], row["asset"], row["scene_ids"]) for row in result["look_checks"]] == [("meera", "d.jpg", [4])]
    assert "faces are not compared" in result["method"]


def test_pool_frames_and_too_few_frames_are_handled():
    scenes = [{"scene_id": 1, "character_ids": ["meera", "kabir"],
               "visual_pool": [{"visual_id": "s1_kabir", "character_ids": ["kabir"]}]}]
    shots = [{"scene_id": 1, "asset": "k.jpg", "visual_id": "s1_kabir"}, {"scene_id": 1, "asset": "both.jpg"},
             {"scene_id": 1, "asset": "card.png", "visual_type": "card"}]
    assets = single_character_assets(shots, scenes)
    assert list(assets) == ["k.jpg"] and assets["k.jpg"]["character_id"] == "kabir"
    assert look_consistency("/missing", shots, scenes)["look_checks"] == []
