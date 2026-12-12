"""Job-scoped reuse of the optimized See-through RGBA handoff."""

import json
import re
import tempfile
from hashlib import sha256
from pathlib import Path
from zipfile import BadZipFile, ZIP_STORED, ZipFile

from PIL import UnidentifiedImageError


def cache_key(request):
    encoded = json.dumps(request, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return sha256(encoded).hexdigest()


def publish(entry, optimized, prepared):
    files = {"info.json": (optimized / "info.json").read_bytes()}
    for ident, tag in prepared.source_tags.items():
        files[f"{tag}.png"] = prepared.assets[ident]
    manifest = {"key": entry.stem, "files": {name: sha256(data).hexdigest() for name, data in files.items()}}
    with tempfile.NamedTemporaryFile(dir=entry.parent, suffix=".tmp", delete=False) as handle:
        temp = Path(handle.name)
    try:
        with ZipFile(temp, "w", compression=ZIP_STORED) as archive:
            for name, data in files.items():
                archive.writestr(name, data)
            archive.writestr("manifest.json", json.dumps(manifest))
        temp.replace(entry)
    finally:
        temp.unlink(missing_ok=True)


def restore(entry, optimized, importer, job_id):
    """Return a validated handoff. A miss or damaged entry leaves no optimized output."""
    try:
        handle = entry.open("rb")
    except FileNotFoundError:
        return "miss", None
    with handle, tempfile.TemporaryDirectory(dir=optimized.parent) as temp:
        stage = Path(temp) / "optimized"
        stage.mkdir()
        try:
            with ZipFile(handle) as archive:
                members = archive.infolist()
                names = {m.filename for m in members}
                if (len(members) != len(names) or len(members) > 256
                        or any(m.compress_type != ZIP_STORED or m.file_size > 32 << 20 for m in members)
                        or sum(m.file_size for m in members) > 256 << 20):
                    raise ValueError("invalid layer archive inventory")
                manifest = json.loads(archive.read("manifest.json"))
                hashes = manifest["files"]
                if (manifest["key"] != entry.stem or names != set(hashes) | {"manifest.json"}
                        or "info.json" not in hashes):
                    raise ValueError("cache key or inventory mismatch")
                for name, digest in hashes.items():
                    if name != "info.json" and not re.fullmatch(r"[a-z][a-z0-9 -]{0,40}\.png", name):
                        raise ValueError("invalid asset name")
                    data = archive.read(name)
                    if sha256(data).hexdigest() != digest:
                        raise ValueError("cache digest mismatch")
                    (stage / name).write_bytes(data)
                prepared = importer(stage, job_id=job_id)
                expected = {f"{tag}.png" for tag in prepared.source_tags.values()}
                if set(hashes) != expected | {"info.json"}:
                    raise ValueError("unexpected layer payload")
        except (BadZipFile, ValueError, KeyError, TypeError, AttributeError, IndexError, EOFError,
                FileNotFoundError, UnidentifiedImageError):
            return "invalid", None
        stage.rename(optimized)
    return "hit", prepared
