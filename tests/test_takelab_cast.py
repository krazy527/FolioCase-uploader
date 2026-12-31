import io
from unittest.mock import Mock

from PIL import Image
import pytest

from foliocase.trials import takelab_cast as cast
from foliocase.trials.takelab import sha256


def test_saved_cast_is_reused_and_only_the_missing_portrait_is_drawn(tmp_path, monkeypatch):
    characters = [
        {"id": "kabir", "appearance": "Lawyer", "reference": {"image_file": "character_references/ref_kabir_1.jpg"}},
        {"id": "anvita", "appearance": "Reporter", "series_portrait": {"file_id": "anvita-canonical"}},
        {"id": "hari", "appearance": "Clerk"},
    ]
    episode = {"episode_id": "ep_test_p1", "script": {"scenes": [], "characters": characters}}
    files = {"ref_kabir_1.jpg": "kabir-saved"}
    monkeypatch.setattr(cast.drive_utils, "find_folder", Mock(return_value="portrait-folder"))
    monkeypatch.setattr(cast.drive_utils, "list_files_in_folder", Mock(return_value=files))

    def generate(_, folder, script, *args, **options):
        assert folder == "episode-folder" and options["portraits_only"] and options["portrait_ids"] == {"hari"}
        script["characters"][2]["reference"] = {"image_file": "character_references/ref_hari_1.jpg"}
        files["ref_hari_1.jpg"] = "hari-generated"

    monkeypatch.setattr(cast.artwork_assets, "upload_visuals", generate)
    image = io.BytesIO()
    Image.new("RGB", (80, 96), "#245473").save(image, format="JPEG")
    download = Mock(return_value=image.getvalue())
    monkeypatch.setattr(cast.artwork_providers, "cloudflare_image_reference", download)
    observed = cast.prepare_cast("drive", "episode-folder", episode, {}, tmp_path / "cast")
    assert set(observed) == {"anvita", "hari", "kabir"}
    assert [call.args[-1] for call in download.call_args_list] == ["anvita-canonical", "hari-generated", "kabir-saved"]
    assert all(path.read_bytes() == image.getvalue() for path in observed.values())
    assert "reference" not in characters[-1]


def test_unapproved_cast_stays_held_without_drawing_or_downloading(tmp_path, monkeypatch):
    episode = {"episode_id": "ep_test_p1", "script": {"characters": [
        {"id": "kabir", "appearance": "Lawyer", "reference": {"image_file": "character_references/ref_kabir_new.jpg"}},
    ]}, "cast_review": {"approved": True, "fingerprint": "old"}}
    monkeypatch.setattr(cast.drive_utils, "find_folder", Mock(return_value="portrait-folder"))
    monkeypatch.setattr(cast.drive_utils, "list_files_in_folder", Mock(return_value={"ref_kabir_new.jpg": "new"}))
    monkeypatch.setattr(cast.drive_utils, "read_json", Mock(side_effect=FileNotFoundError))
    upload, download = Mock(), Mock()
    monkeypatch.setattr(cast.artwork_assets, "upload_visuals", upload)
    monkeypatch.setattr(cast.artwork_providers, "cloudflare_image_reference", download)
    with pytest.raises(ValueError, match="approve the saved portraits"):
        cast.prepare_cast("drive", "episode-folder", episode, {}, tmp_path)
    upload.assert_not_called()
    download.assert_not_called()


def test_recovery_finds_a_saved_portrait_when_m2_did_not_persist_its_link(tmp_path, monkeypatch):
    episode = {"episode_id": "ep_test_p1", "script": {"scenes": [], "characters": [
        {"id": "unrendered"},
        {"id": "hari", "appearance": "Clerk"},
    ]}}
    brand = {"visual_style_suffix": "Storyboard ink"}
    files = {"ref_hari_ee951bf343.jpg": "matching-portrait", "ref_hari_0123456789.jpg": "another-portrait"}
    monkeypatch.setattr(cast.drive_utils, "find_folder", Mock(return_value="portrait-folder"))
    monkeypatch.setattr(cast.drive_utils, "list_files_in_folder", Mock(return_value=files))
    upload = Mock()
    monkeypatch.setattr(cast.artwork_assets, "upload_visuals", upload)
    image = io.BytesIO()
    Image.new("RGB", (80, 96), "#245473").save(image, format="JPEG")
    download = Mock(return_value=image.getvalue())
    monkeypatch.setattr(cast.artwork_providers, "cloudflare_image_reference", download)

    recovered = cast.prepare_cast("drive", "episode-folder", episode, brand, tmp_path / "recovery", cached_only=True)
    episode["script"]["characters"][1]["reference"] = {"image_file": "character_references/ref_hari_ee951bf343.jpg"}
    linked = cast.prepare_cast("drive", "episode-folder", episode, brand, tmp_path / "normal")
    assert sha256(recovered["hari"]) == sha256(linked["hari"])
    assert [call.args[-1] for call in download.call_args_list] == ["matching-portrait", "matching-portrait"]

    files.pop("ref_hari_ee951bf343.jpg")
    with pytest.raises(ValueError, match="saved Drive portraits for hari"):
        cast.prepare_cast("drive", "episode-folder", episode, brand, tmp_path / "missing", cached_only=True)
    assert download.call_count == 2
    upload.assert_not_called()
