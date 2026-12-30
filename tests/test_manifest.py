import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _manifest() -> dict:
    return json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))


def test_manifest_is_declarative_schema_3_zero_permission():
    manifest = _manifest()
    assert manifest["schema"] == 3
    assert manifest["runtime"] == "declarative"
    assert manifest["id"] == "genre_short_commercial"
    assert manifest["permissions"] == []
    assert "entry" not in manifest
    assert manifest["marketplace"]["official"] is True
    assert manifest["marketplace"]["license"] == "MIT"
    assert not (ROOT / "plugin").exists()
    assert not (ROOT / "wheels").exists()


def test_manifest_declares_materials_blueprint_fields_and_mounts():
    manifest = _manifest()
    contributes = manifest["contributes"]
    by_label = {item["label"]: item for item in contributes["material_types"]}
    assert {"短篇选题与开局对比卡", "发后数据复盘卡"} <= set(by_label)
    comparison_labels = {field["label"] for field in by_label["短篇选题与开局对比卡"]["fields"]}
    assert {"标题候选", "导语钩子", "四维评分", "选定结局"} <= comparison_labels
    review_labels = {field["label"] for field in by_label["发后数据复盘卡"]["fields"]}
    assert {"24h 观察", "72h 观察", "7d 观察", "完读与转化"} <= review_labels
    assert {item["key"] for item in contributes["blueprint_fields"]} == {
        "opening_variant_id", "paywall_hook", "emotion_target"
    }
    for item in contributes["skills"] + contributes["knowledge"]:
        assert (ROOT / item["path"]).is_file(), item["path"]


def test_license_and_notice_keep_upstream_attribution():
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    assert license_text.startswith("MIT License")
    assert "LanyXiaosheng" in license_text
    assert "LanyXiaosheng/bookflow-skill" in notice
    assert "MIT" in notice
