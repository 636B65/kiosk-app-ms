import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_sync_pins_every_kiosk_image_even_after_skipped_releases(tmp_path):
    overlay = tmp_path / "kustomization.yaml"
    source = (ROOT / "deploy/overlays/prod/kustomization.yaml").read_text()
    fixture = source.replace("images:\n", "images:\n  - name: example.org/other\n    newTag: 1.0.0\n")
    overlay.write_text(fixture)
    expected = yaml.safe_load(fixture)
    updated = 0
    for image in expected["images"]:
        if image["name"].startswith("ghcr.io/636b65/kiosk-app-ms/"):
            image["newTag"] = "9.0.4"
            updated += 1
    assert updated == 9
    subprocess.run(["bash", ROOT / "scripts/pin-images.sh", "9.0.4", overlay], check=True)
    assert yaml.safe_load(overlay.read_text()) == expected


def test_invalid_release_leaves_overlay_alone(tmp_path):
    overlay = tmp_path / "kustomization.yaml"
    original = (ROOT / "deploy/overlays/prod/kustomization.yaml").read_text()
    overlay.write_text(original)
    result = subprocess.run(["bash", ROOT / "scripts/pin-images.sh", "main", overlay])
    assert result.returncode != 0
    assert overlay.read_text() == original
