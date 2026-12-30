#!/usr/bin/env python3
"""Build, sign, and inspect Yanxu Story ``.yxplugin`` packages (manifest schema 1–3).

This script is deliberately standalone: plugin authors do not need the Yanxu Story
source tree. It implements the same Ed25519 signature payload as the host's package
verifier:

    {"schema": 1, "manifest": <manifest.json>, "files": {path: sha256}}

Schema 3 packages may carry read-only ``skills/`` and ``knowledge/`` mounts and may
use ``runtime: "declarative"`` (zero-permission, no Python process, no entry).

Usage::

    python scripts/pack_plugin.py keygen --out keys/publisher.json
    python scripts/pack_plugin.py pack . --key keys/publisher.json \
        --out dist/<id>-<version>.yxplugin
    python scripts/pack_plugin.py inspect dist/<id>-<version>.yxplugin
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import re
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

PACKAGED_ROOT_FILES = frozenset({"manifest.json", "signature.json", "README.md", "README.txt", "LICENSE", "LICENSE.md", "NOTICE"})
PACKAGED_PREFIXES = ("plugin/", "wheels/", "skills/", "knowledge/")
ALLOWED_PERMISSIONS = frozenset({
    "notes:read", "notes:write", "network", "storage", "log",
    "agent:tools", "ui:pages", "story:read", "story:propose", "provider:read",
})
MANIFEST_SCHEMAS = frozenset({1, 2, 3})
MANIFEST_RUNTIMES = ("python", "declarative")
SIGNATURE_SCHEMA = 1
MAX_PACKAGE_BYTES = 20 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 80 * 1024 * 1024
MAX_ENTRIES = 2_000
MAX_FILE_BYTES = 20 * 1024 * 1024
DECLARATIVE_FORBIDDEN_SUFFIXES = (
    ".py", ".pyw", ".sh", ".bash", ".zsh", ".bat", ".cmd", ".ps1",
    ".exe", ".dll", ".so", ".dylib", ".js", ".mjs", ".cjs", ".jar", ".class",
)
ID_NAME = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
VERSION_RE = re.compile(r"^[0-9]+(?:\.[0-9]+){1,3}(?:[-+][0-9A-Za-z.-]+)?$")
ENTRY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*:[A-Za-z_][A-Za-z0-9_]*$")
KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
MOUNT_NAME_RE = re.compile(r"^[a-z][a-z0-9_\-]{1,63}$")
MATERIAL_BASE_KINDS = frozenset({
    "generic", "world", "character", "organization", "faction", "place",
    "world_rule", "object", "term",
})
MATERIAL_TYPES_MAX = 8
MATERIAL_FIELDS_MAX = 20
BLUEPRINT_FIELDS_MAX = 8


class PackageError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def fingerprint_of(public_key_b64: str) -> str:
    return "sha256:" + hashlib.sha256(base64.b64decode(public_key_b64)).hexdigest()


def _safe_name(name: str) -> bool:
    if name.startswith(("/", "\\")) or "\\" in name or "\x00" in name:
        return False
    if re.match(r"^[A-Za-z]:", name):
        return False
    parts = name.split("/")
    return all(part not in ("", ".", "..") for part in parts)


def validate_manifest(manifest: dict[str, Any]) -> None:
    """Mirror the host's schema 1–3 manifest rules (single-file, no host imports)."""
    if manifest.get("schema") not in MANIFEST_SCHEMAS:
        raise PackageError("unsupported_schema", "manifest.schema must be 1, 2 or 3")
    raw_runtime = manifest.get("runtime", "python")
    if raw_runtime not in MANIFEST_RUNTIMES:
        raise PackageError("invalid_manifest", "runtime must be python or declarative")
    runtime = str(raw_runtime)
    if runtime == "declarative" and manifest.get("schema") != 3:
        raise PackageError("invalid_declarative_plugin", "declarative runtime requires schema 3")
    required = ("id", "name", "version", "publisher")
    for field in required:
        if not isinstance(manifest.get(field), str) or not manifest[field].strip():
            raise PackageError("invalid_manifest", f"manifest.{field} is required")
    if not ID_NAME.match(manifest["id"]):
        raise PackageError("invalid_manifest", "manifest.id must be lowercase letters/digits/underscore")
    if not VERSION_RE.match(manifest["version"]):
        raise PackageError("invalid_manifest", "manifest.version is not a valid version")
    if runtime == "declarative":
        if manifest.get("entry") not in (None, ""):
            raise PackageError("invalid_declarative_plugin", "declarative plugin cannot declare entry")
    else:
        entry = manifest.get("entry")
        if not isinstance(entry, str) or not ENTRY_RE.match(entry):
            raise PackageError("invalid_manifest", "python plugin requires entry package.module:Class")
    permissions = manifest.get("permissions", [])
    if not isinstance(permissions, list) or not all(isinstance(item, str) for item in permissions):
        raise PackageError("invalid_manifest", "manifest.permissions must be a list of strings")
    unknown = sorted(set(permissions) - ALLOWED_PERMISSIONS)
    if unknown:
        raise PackageError("unknown_permission", f"unknown permissions: {', '.join(unknown)}")
    if runtime == "declarative" and permissions:
        raise PackageError("invalid_declarative_plugin", "declarative plugin must not declare permissions")
    if "notes:write" in permissions and "notes:read" not in permissions:
        raise PackageError("invalid_manifest", "notes:write requires notes:read")
    contributes = manifest.get("contributes")
    if contributes is not None and manifest.get("schema") == 1:
        raise PackageError("invalid_manifest", "contributes requires schema 2 or 3")
    if runtime == "declarative" and not isinstance(contributes, dict):
        raise PackageError("invalid_declarative_plugin", "declarative plugin requires contributes")
    if not isinstance(contributes, dict):
        if contributes is not None:
            raise PackageError("invalid_manifest", "contributes must be an object")
        return
    if runtime == "python" and manifest.get("schema") == 2:
        for key in ("material_types", "blueprint_fields"):
            if key in contributes:
                raise PackageError("invalid_manifest", f"contributes.{key} requires schema 3")
    if "material_types" in contributes:
        _validate_material_types(contributes["material_types"])
    if "blueprint_fields" in contributes:
        _validate_blueprint_fields(contributes["blueprint_fields"])
    for field, suffixes in (("skills", (".md",)), ("knowledge", (".md", ".json"))):
        raw = contributes.get(field)
        if raw is None:
            continue
        if manifest.get("schema") != 3:
            raise PackageError("invalid_manifest", f"contributes.{field} requires schema 3")
        if not isinstance(raw, list):
            raise PackageError("invalid_manifest", f"contributes.{field} must be a list")
        seen: set[str] = set()
        for index, item in enumerate(raw):
            if not isinstance(item, dict):
                raise PackageError("invalid_manifest", f"contributes.{field}[{index}] must be an object")
            name = item.get("name")
            path = item.get("path")
            if not isinstance(name, str) or not MOUNT_NAME_RE.match(name) or name in seen:
                raise PackageError("invalid_manifest", f"contributes.{field}[{index}].name is invalid or duplicated")
            seen.add(name)
            if (
                not isinstance(path, str)
                or not path.startswith(f"{field}/")
                or ".." in path.split("/")
                or "\\" in path
                or any(part.startswith(".") for part in path.split("/"))
            ):
                raise PackageError("invalid_manifest", f"contributes.{field}[{index}].path must stay under {field}/")
            if not path.lower().endswith(suffixes):
                raise PackageError("invalid_manifest", f"contributes.{field}[{index}] extension is not supported")


def _validate_material_types(raw: Any) -> None:
    if not isinstance(raw, list) or len(raw) > MATERIAL_TYPES_MAX:
        raise PackageError("invalid_manifest", f"material_types must be a list of at most {MATERIAL_TYPES_MAX}")
    seen_keys: set[str] = set()
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise PackageError("invalid_manifest", f"material_types[{index}] must be an object")
        key = item.get("key")
        if not isinstance(key, str) or not KEY_RE.match(key) or key in seen_keys:
            raise PackageError("invalid_manifest", f"material_types[{index}].key is invalid or duplicated")
        seen_keys.add(key)
        label = item.get("label")
        if not isinstance(label, str) or not label.strip() or len(label.strip()) > 80:
            raise PackageError("invalid_manifest", f"material_types[{index}].label is required")
        base_kind = item.get("base_kind", "generic")
        if base_kind not in MATERIAL_BASE_KINDS:
            raise PackageError("invalid_manifest", f"material_types[{index}].base_kind is not supported")
        fields = item.get("fields", [])
        if not isinstance(fields, list) or len(fields) > MATERIAL_FIELDS_MAX:
            raise PackageError("invalid_manifest", f"material_types[{index}].fields must have at most {MATERIAL_FIELDS_MAX} items")
        seen_fields: set[str] = set()
        for field_index, field in enumerate(fields):
            if not isinstance(field, dict):
                raise PackageError("invalid_manifest", f"material_types[{index}].fields[{field_index}] must be an object")
            field_key = field.get("key")
            if not isinstance(field_key, str) or not KEY_RE.match(field_key) or field_key in seen_fields:
                raise PackageError("invalid_manifest", f"material_types[{index}] has an invalid or duplicated field key")
            seen_fields.add(field_key)
            if not isinstance(field.get("label"), str) or not field["label"].strip():
                raise PackageError("invalid_manifest", f"material_types[{index}].fields[{field_index}].label is required")
            field_type = field.get("type", "text")
            if field_type not in {"text", "number", "select", "boolean"}:
                raise PackageError("invalid_manifest", f"material_types[{index}].fields[{field_index}].type is unsupported")
            if field_type == "select":
                options = field.get("options")
                if not isinstance(options, list) or not options or not all(
                    isinstance(option, str) and option.strip() for option in options
                ):
                    raise PackageError("invalid_manifest", "select fields must give non-empty options")
            elif field.get("options") is not None:
                raise PackageError("invalid_manifest", "options only apply to select fields")


def _validate_blueprint_fields(raw: Any) -> None:
    if not isinstance(raw, list) or len(raw) > BLUEPRINT_FIELDS_MAX:
        raise PackageError("invalid_manifest", f"blueprint_fields must be a list of at most {BLUEPRINT_FIELDS_MAX}")
    seen: set[str] = set()
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise PackageError("invalid_manifest", f"blueprint_fields[{index}] must be an object")
        key = item.get("key")
        if not isinstance(key, str) or not KEY_RE.match(key) or key in seen:
            raise PackageError("invalid_manifest", f"blueprint_fields[{index}].key is invalid or duplicated")
        seen.add(key)
        if not isinstance(item.get("label", key), str) or not item.get("label", key).strip():
            raise PackageError("invalid_manifest", f"blueprint_fields[{index}].label is required")
        if item.get("type", "text") not in {"text", "short_string_list"}:
            raise PackageError("invalid_manifest", f"blueprint_fields[{index}].type is unsupported")


def _read_files(source: Path) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    for path in sorted(source.rglob("*")):
        if not path.is_file() or path.name == "signature.json":
            continue
        relative = path.relative_to(source).as_posix()
        if not _safe_name(relative):
            raise PackageError("unsafe_path", f"unsafe path: {relative}")
        if any(part.startswith(".") for part in relative.split("/")):
            # Top-level repo metadata such as .gitattributes/.gitignore is not packaged;
            # hidden files *inside* packaged roots are still rejected.
            if relative.split("/", 1)[0] in {"plugin", "wheels", "skills", "knowledge"}:
                raise PackageError("unsafe_path", f"hidden file is not allowed: {relative}")
            continue
        if relative not in PACKAGED_ROOT_FILES and not relative.startswith(PACKAGED_PREFIXES):
            continue
        files[relative] = path.read_bytes()
        if len(files[relative]) > MAX_FILE_BYTES:
            raise PackageError("too_large", f"file too large: {relative}")
    if "manifest.json" not in files:
        raise PackageError("missing_manifest", "manifest.json is required at the package root")
    return files


def _read_key(path: Path) -> Ed25519PrivateKey:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("algorithm") != "ed25519" or not isinstance(data.get("private_key"), str):
        raise PackageError("invalid_key", "not an ed25519 key generated by pack_plugin.py keygen")
    return Ed25519PrivateKey.from_private_bytes(base64.b64decode(data["private_key"]))


def keygen(out: Path) -> None:
    private = Ed25519PrivateKey.generate()
    raw_private = private.private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption()
    )
    raw_public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    public_b64 = base64.b64encode(raw_public).decode("ascii")
    material = {
        "algorithm": "ed25519",
        "private_key": base64.b64encode(raw_private).decode("ascii"),
        "public_key": public_b64,
        "fingerprint": fingerprint_of(public_b64),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(material, indent=2) + "\n", encoding="utf-8")
    os.chmod(out, 0o600)
    print(f"publisher key: {out}")
    print(f"fingerprint: {material['fingerprint']}")


def pack(source: Path, key_path: Path, out: Path) -> Path:
    files = _read_files(source)
    manifest = json.loads(files["manifest.json"].decode("utf-8"))
    validate_manifest(manifest)
    runtime = manifest.get("runtime", "python")
    if runtime == "declarative":
        for path in files:
            if path.startswith(("plugin/", "wheels/")):
                raise PackageError("invalid_declarative_plugin", f"declarative plugin cannot include code: {path}")
            if path.startswith(("skills/", "knowledge/")) and path.lower().endswith(DECLARATIVE_FORBIDDEN_SUFFIXES):
                raise PackageError("executable_not_allowed", f"skills/knowledge cannot contain executables: {path}")
    else:
        entry = manifest["entry"].split(":", 1)[0].replace(".", "/")
        if f"{entry}.py" not in files and f"{entry}/__init__.py" not in files:
            raise PackageError("entry_missing", f"entry module is missing: {entry}")
    contributes = manifest.get("contributes") or {}
    for field in ("skills", "knowledge"):
        for mount in contributes.get(field, []) or []:
            if mount["path"] not in files:
                raise PackageError("missing_mount", f"declared mount file is missing: {mount['path']}")
        for path in files:
            if path.startswith(f"{field}/") and path.lower().endswith(DECLARATIVE_FORBIDDEN_SUFFIXES):
                raise PackageError("executable_not_allowed", f"skills/knowledge cannot contain executables: {path}")

    private = _read_key(key_path)
    public_b64 = base64.b64encode(
        private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    ).decode("ascii")
    fingerprint = fingerprint_of(public_b64)
    payload = {
        "schema": SIGNATURE_SCHEMA,
        "manifest": manifest,
        "files": {
            path: hashlib.sha256(content).hexdigest()
            for path, content in files.items()
            if path not in {"manifest.json", "signature.json"}
        },
    }
    signature = private.sign(canonical_json(payload))
    signature_doc = {
        "algorithm": "ed25519",
        "key_id": fingerprint,
        "public_key": public_b64,
        "signature": base64.b64encode(signature).decode("ascii"),
        "signed_at": datetime.now(UTC).isoformat(),
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for relative, content in files.items():
            info = zipfile.ZipInfo(relative, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, content)
        archive.writestr("signature.json", json.dumps(signature_doc, ensure_ascii=False, indent=2) + "\n")
    blob = buffer.getvalue()
    verified = verify_package(blob)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(blob)
    print(f"package: {out} ({len(blob)} bytes)")
    print(f"plugin: {verified['manifest']['id']} {verified['manifest']['version']}")
    print(f"fingerprint: {verified['fingerprint']}")
    return out


def verify_package(blob: bytes) -> dict[str, Any]:
    if len(blob) > MAX_PACKAGE_BYTES:
        raise PackageError("too_large", "package exceeds 20 MB")
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            infos = [info for info in archive.infolist() if not info.is_dir()]
            if len(infos) > MAX_ENTRIES:
                raise PackageError("too_large", "package has too many entries")
            names = [info.filename for info in infos]
            if "signature.json" not in names or "manifest.json" not in names:
                raise PackageError("missing_signature", "package is missing manifest.json or signature.json")
            if len(names) != len(set(names)):
                raise PackageError("duplicate_entry", "package has duplicate entries")
            total = 0
            hashes: dict[str, str] = {}
            for info in infos:
                name = info.filename
                if not _safe_name(name):
                    raise PackageError("unsafe_path", f"unsafe path: {name}")
                if not (name in PACKAGED_ROOT_FILES or name.startswith(PACKAGED_PREFIXES)):
                    raise PackageError("unsafe_path", f"unexpected top-level file: {name}")
                if any(part.startswith(".") for part in name.split("/")):
                    raise PackageError("unsafe_path", f"hidden file is not allowed: {name}")
                if (info.external_attr >> 16 & 0o170000) == 0o120000:
                    raise PackageError("unsafe_path", f"symlinks are not allowed: {name}")
                if info.file_size > MAX_FILE_BYTES or total + info.file_size > MAX_UNCOMPRESSED_BYTES:
                    raise PackageError("too_large", "package expands too much")
                total += info.file_size
                hashes[name] = hashlib.sha256(archive.read(info)).hexdigest()
            manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
            validate_manifest(manifest)
            contributes = manifest.get("contributes") or {}
            for field in ("skills", "knowledge"):
                for mount in contributes.get(field, []) or []:
                    if mount["path"] not in hashes:
                        raise PackageError("missing_mount", f"declared mount file is missing: {mount['path']}")
            runtime = manifest.get("runtime", "python")
            if runtime == "declarative":
                if any(name.startswith(("plugin/", "wheels/")) for name in hashes):
                    raise PackageError("invalid_declarative_plugin", "declarative plugin cannot include code")
            else:
                entry = manifest["entry"].split(":", 1)[0].replace(".", "/")
                if f"{entry}.py" not in hashes and f"{entry}/__init__.py" not in hashes:
                    raise PackageError("entry_missing", f"entry module is missing: {entry}")
            for name in hashes:
                if name.startswith(("skills/", "knowledge/")) and name.lower().endswith(DECLARATIVE_FORBIDDEN_SUFFIXES):
                    raise PackageError("executable_not_allowed", f"skills/knowledge cannot contain executables: {name}")
            signature_doc = json.loads(archive.read("signature.json").decode("utf-8"))
            public_b64 = signature_doc.get("public_key")
            if not isinstance(public_b64, str) or signature_doc.get("algorithm") != "ed25519":
                raise PackageError("invalid_signature", "unsupported signature")
            fingerprint = fingerprint_of(public_b64)
            if signature_doc.get("key_id") not in (None, "", fingerprint):
                raise PackageError("invalid_signature", "signature key_id does not match the public key")
            files = {name: digest for name, digest in hashes.items() if name not in {"manifest.json", "signature.json"}}
            payload = {"schema": SIGNATURE_SCHEMA, "manifest": manifest, "files": files}
            try:
                Ed25519PublicKey.from_public_bytes(base64.b64decode(public_b64, validate=True)).verify(
                    base64.b64decode(signature_doc["signature"], validate=True), canonical_json(payload)
                )
            except (InvalidSignature, ValueError) as exc:
                raise PackageError("invalid_signature", "invalid signature") from exc
    except (zipfile.BadZipFile, UnicodeDecodeError, json.JSONDecodeError, KeyError) as exc:
        raise PackageError("invalid_archive", f"cannot read package: {exc}") from exc
    return {
        "manifest": manifest,
        "fingerprint": fingerprint,
        "files": files,
        "archive_sha256": hashlib.sha256(blob).hexdigest(),
    }


def inspect(path: Path) -> None:
    result = verify_package(path.read_bytes())
    print(json.dumps(
        {
            "manifest": result["manifest"],
            "fingerprint": result["fingerprint"],
            "archive_sha256": result["archive_sha256"],
        },
        ensure_ascii=False,
        indent=2,
    ))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    keygen_parser = sub.add_parser("keygen")
    keygen_parser.add_argument("--out", required=True, type=Path)
    pack_parser = sub.add_parser("pack")
    pack_parser.add_argument("source", type=Path)
    pack_parser.add_argument("--key", required=True, type=Path)
    pack_parser.add_argument("--out", required=True, type=Path)
    inspect_parser = sub.add_parser("inspect")
    inspect_parser.add_argument("package", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "keygen":
            keygen(args.out)
        elif args.command == "pack":
            pack(args.source, args.key, args.out)
        else:
            inspect(args.package)
    except PackageError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
