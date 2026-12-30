import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import pack_plugin  # noqa: E402


def _copy_pack_source(target: Path) -> None:
    for path in ROOT.rglob("*"):
        if not path.is_file() or ".git" in path.parts or path.suffix == ".pyc":
            continue
        relative = path.relative_to(ROOT)
        if relative.parts[0] in {"tests", "scripts", ".github"} or relative.name in {
            "pyproject.toml", "requirements-dev.txt", ".gitignore", ".gitattributes",
            "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md",
        }:
            continue
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(path.read_bytes())


def test_declarative_pack_round_trip_contains_only_assets(tmp_path):
    key = tmp_path / "key.json"
    pack_plugin.keygen(key)
    out = pack_plugin.pack(ROOT, key, tmp_path / "pkg.yxplugin")
    verified = pack_plugin.verify_package(out.read_bytes())
    assert verified["manifest"]["runtime"] == "declarative"
    assert verified["manifest"]["permissions"] == []
    assert "skills/short-commercial-flow/SKILL.md" in verified["files"]
    assert "knowledge/checklist.json" in verified["files"]
    assert "knowledge/playbook.md" in verified["files"]
    assert "LICENSE" in verified["files"]
    assert not any(name.startswith(("plugin/", "wheels/")) for name in verified["files"])
    assert "manifest.json" not in verified["files"]


def test_declarative_pack_rejects_any_declared_permission(tmp_path):
    source = tmp_path / "src"
    _copy_pack_source(source)
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
    manifest["permissions"] = ["story:read"]
    (source / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    key = tmp_path / "key.json"
    pack_plugin.keygen(key)
    with pytest.raises(pack_plugin.PackageError) as caught:
        pack_plugin.pack(source, key, tmp_path / "bad.yxplugin")
    assert caught.value.code == "invalid_declarative_plugin"


def test_tampered_skill_byte_is_rejected(tmp_path):
    key = tmp_path / "key.json"
    pack_plugin.keygen(key)
    out = pack_plugin.pack(ROOT, key, tmp_path / "pkg.yxplugin")
    with zipfile.ZipFile(io.BytesIO(out.read_bytes())) as source:
        entries = {info.filename: source.read(info) for info in source.infolist()}
    entries["skills/short-commercial-flow/SKILL.md"] += b"\ntampered\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    with pytest.raises(pack_plugin.PackageError) as caught:
        pack_plugin.verify_package(buffer.getvalue())
    assert caught.value.code == "invalid_signature"
