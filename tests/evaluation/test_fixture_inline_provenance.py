"""Every golden-set-family record must carry its declared inline provenance.

The failure this prevents: a record copied out of one of the committed fixtures
looks like authoritative regulatory text because the sidecar that classifies the
file does not travel with it. ``DATA_MANIFEST.json`` declares the expected class
and the record marker; this test checks the records themselves match that
declaration instead of trusting the manifest alone.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFEST = REPO_ROOT / "DATA_MANIFEST.json"

SYNTHETIC_ASSETS = (
    "tests/evaluation/golden_set.jsonl",
    "tests/evaluation/golden_set_expanded.jsonl",
    "tests/evaluation/sample_golden_set.jsonl",
    "tests/evaluation/answer_eval_set.jsonl",
    "tests/evaluation/golden_set_v2/annotation_workpackage_v1.jsonl",
    "offline/finetune_data.json",
)


@pytest.fixture(scope="module")
def manifest_assets() -> dict[str, dict]:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return {asset["path"]: asset for asset in manifest["assets"]}


def _records(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".json":
        decoded = json.loads(text)
        assert isinstance(decoded, list), f"{path} must be a JSON array of records"
        return decoded
    return [json.loads(line) for line in text.splitlines() if line.strip()]


@pytest.mark.parametrize("asset_path", SYNTHETIC_ASSETS)
def test_manifest_declares_inline_data_class_marker(asset_path: str, manifest_assets: dict[str, dict]) -> None:
    asset = manifest_assets[asset_path]

    assert asset["class"] == "SYNTHETIC"
    assert asset["record_marker"] == "inline:_data_class"
    assert "record_marker_absent_reason" not in asset


@pytest.mark.parametrize("asset_path", SYNTHETIC_ASSETS)
def test_every_record_carries_the_manifest_class(asset_path: str, manifest_assets: dict[str, dict]) -> None:
    expected = manifest_assets[asset_path]["class"]
    records = _records(REPO_ROOT / asset_path)

    assert records, f"{asset_path} has no records"
    for index, record in enumerate(records):
        assert record.get("_data_class") == expected, f"{asset_path} record {index} lacks _data_class={expected!r}"
