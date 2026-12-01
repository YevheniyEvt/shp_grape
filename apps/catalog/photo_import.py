"""
Bulk import of variety photos from a ZIP archive.

A file belongs to a variety by its name: `<slug>.jpg` or `<slug>_2.jpg`; folders are ignored.
The archive comes from the admin, but it is still checked like any upload: the number and the
real (unpacked) size of the files are limited, and every file must be an image.
"""

import hashlib
import io
import re
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import BinaryIO

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile, File
from django.db import transaction
from django.forms import ImageField
from django.utils.translation import gettext as _

from apps.catalog import services
from apps.catalog.models import Variety

MAX_FILES = 500
MAX_FILE_SIZE = 15 * 1024 * 1024
MAX_TOTAL_SIZE = 200 * 1024 * 1024
EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")

_NAME_RE = re.compile(r"(?P<slug>[-a-z0-9]+?)(?:_(?P<number>\d{1,4}))?", re.IGNORECASE)


class ArchiveError(Exception):
    """The archive as a whole cannot be used."""


@dataclass
class PhotoReport:
    """What happened (or would happen) to every file."""

    added: list[tuple[str, str]] = field(default_factory=list)  # (file, variety name)
    duplicates: list[str] = field(default_factory=list)
    errors: list[tuple[str, str]] = field(default_factory=list)  # (file, reason)


def parse_name(filename: str) -> tuple[str, int] | None:
    """`folder/rubin_2.JPG` -> ("rubin", 2); None for other names."""
    path = PurePosixPath(filename.replace("\\", "/"))
    if path.suffix.lower() not in EXTENSIONS:
        return None
    match = _NAME_RE.fullmatch(path.stem)
    return (match["slug"].lower(), int(match["number"] or 0)) if match else None


def _is_junk(name: str) -> bool:
    path = PurePosixPath(name.replace("\\", "/"))
    return name.endswith("/") or "__MACOSX" in path.parts or path.name.startswith(".")


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _existing_digests(variety: Variety) -> set[str]:
    digests = set()
    for photo in variety.photos.all():
        try:
            with photo.image.open("rb") as file:
                digests.add(_digest(file.read()))
        except OSError:
            # A missing file must not block the import of new ones.
            continue
    return digests


def _read(archive: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes:
    """Read a member without trusting the size written in the archive."""
    with archive.open(info) as member:
        content = member.read(MAX_FILE_SIZE + 1)
    if len(content) > MAX_FILE_SIZE:
        raise ValidationError(
            _("The file is larger than %(size)d MB.") % {"size": MAX_FILE_SIZE // 1024**2}
        )
    return content


def _validate_image(name: str, content: bytes) -> None:
    ImageField().clean(File(io.BytesIO(content), name=name))


def _members(archive: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    members = [info for info in archive.infolist() if not _is_junk(info.filename)]
    if not members:
        raise ArchiveError(_("There are no files in the archive."))
    if len(members) > MAX_FILES:
        raise ArchiveError(_("The archive has more than %(count)d files.") % {"count": MAX_FILES})
    # Photos of a variety are added in the order of their numbers.
    return sorted(members, key=lambda info: (parse_name(info.filename) or ("", 0), info.filename))


@dataclass
class _Candidate:
    name: str
    variety: Variety
    content: bytes


def _candidates(archive: zipfile.ZipFile, report: PhotoReport) -> Iterator[_Candidate]:
    members = _members(archive)
    names = {info.filename: parse_name(info.filename) for info in members}
    slugs = {parsed[0] for parsed in names.values() if parsed}
    varieties = Variety.objects.prefetch_related("photos").in_bulk(slugs, field_name="slug")
    digests: dict[str, set[str]] = {}
    total = 0
    for info in members:
        name = info.filename
        parsed = names[name]
        if parsed is None:
            report.errors.append((name, _("Name the file <slug>_1.jpg (jpg, png or webp).")))
            continue
        variety = varieties.get(parsed[0])
        if variety is None:
            report.errors.append((name, _("There is no variety “%(slug)s”.") % {"slug": parsed[0]}))
            continue
        try:
            content = _read(archive, info)
            total += len(content)
            if total > MAX_TOTAL_SIZE:
                raise ArchiveError(
                    _("The unpacked files are larger than %(size)d MB.")
                    % {"size": MAX_TOTAL_SIZE // 1024**2}
                )
            _validate_image(PurePosixPath(name.replace("\\", "/")).name, content)
        except ValidationError as error:
            report.errors.append((name, " ".join(error.messages)))
            continue
        except zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, EOFError:
            # Damaged, encrypted or compressed in an unsupported way.
            report.errors.append((name, _("The file cannot be unpacked.")))
            continue
        known = digests.setdefault(variety.slug, set())
        if not known:
            known |= _existing_digests(variety)
        digest = _digest(content)
        if digest in known:
            report.duplicates.append(name)
            continue
        known.add(digest)
        yield _Candidate(name, variety, content)


def import_photos(file: BinaryIO, dry_run: bool = False) -> PhotoReport:
    """
    Add the photos of the archive to their varieties; `dry_run` only builds the report.

    Photos a variety already has are skipped, so the same archive can be loaded again. Nothing
    is saved when any file has an error.
    """
    report = PhotoReport()
    by_variety: dict[int, tuple[Variety, list[ContentFile]]] = {}
    try:
        with zipfile.ZipFile(file) as archive, transaction.atomic():
            for item in _candidates(archive, report):
                report.added.append((item.name, item.variety.name))
                if dry_run or report.errors:
                    continue
                name = PurePosixPath(item.name.replace("\\", "/")).name
                files = by_variety.setdefault(item.variety.pk, (item.variety, []))[1]
                files.append(ContentFile(item.content, name=name))
            if not report.errors:
                for variety, files in by_variety.values():
                    services.add_photos(variety, files)
    except zipfile.BadZipFile as error:
        raise ArchiveError(_("This is not a ZIP archive.")) from error
    return report
