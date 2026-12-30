import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_knowledge_checklist_is_valid_json_manifest():
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    paths = {item["path"] for item in manifest["contributes"]["knowledge"]}
    assert "knowledge/checklist.json" in paths
    checklist = json.loads((ROOT / "knowledge" / "checklist.json").read_text(encoding="utf-8"))
    assert checklist["version"] == 1
    assert len(checklist["items"]) >= 4
    assert "knowledge/playbook.md" in paths
    assert "多开局" in (ROOT / "knowledge" / "playbook.md").read_text(encoding="utf-8")


def test_skill_is_read_only_and_requires_author_confirmation_before_outline_lock():
    text = (ROOT / "skills" / "short-commercial-flow" / "SKILL.md").read_text(encoding="utf-8")
    assert "多开局" in text
    assert "人工确认" in text
    assert "复盘" in text
    assert "只读" in text
