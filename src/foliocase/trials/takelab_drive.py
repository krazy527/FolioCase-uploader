"""Keep a verified TakeLab scene bundle alongside its private Drive Trial."""

from pathlib import Path
import shutil
from zipfile import ZipFile, ZipInfo

from foliocase.publishing.production_review import file_digest
from foliocase.services.drive_utils import get_or_create_folder, list_file_metadata, upload_review_asset
from foliocase.trials.takelab import INPUT_FILES, bundle_plan, sha256


def save_bundle(drive, trial_folder, bundle, work_dir):
    plan = bundle_plan(bundle)
    archive = Path(work_dir) / "takelab.zip"
    paths = ("render_plan.json", *(f"input/{name}" for name in INPUT_FILES if name in plan["files"]))
    with ZipFile(archive, "w") as package:
        for name in paths:
            # Stable member timestamps make an identical bundle safe to reuse across runner retries.
            with (bundle / name).open("rb") as source, package.open(ZipInfo(name), "w") as destination:
                shutil.copyfileobj(source, destination)
    if bundle_plan(bundle) != plan:
        raise ValueError("The TakeLab bundle changed while being packed.")

    name = f"scene-{plan['source']['scene_id']}-{sha256(archive)[:24]}.zip"
    checksum = file_digest(archive)
    folder = get_or_create_folder(drive, "takelab", trial_folder)
    saved = list_file_metadata(drive, folder).get(name)
    if saved is None:
        saved = upload_review_asset(drive, name, archive, "application/zip", folder)
    if saved.get("md5Checksum") != checksum:
        raise ValueError(f"Drive checksum mismatch for TakeLab bundle {name}.")
    return name
