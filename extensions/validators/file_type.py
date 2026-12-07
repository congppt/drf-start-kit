"""
File types, and validation of an upload's type by its extension and content.

A ``FileType`` maps each extension to a sniffer that checks the file's first
bytes (magic bytes). To add a format, declare a ``FileType`` with a unique ``key``.

Checking only the extension lets ``virus.exe`` renamed to ``virus.pdf`` through,
and ``Content-Type`` is sent by the client, so it is easier still to fake.
Given a file, ``FileTypeValidator`` requires an allowed extension **and** content
matching it; given a file name, as for a presigned upload straight to storage,
it checks the name and extension only::

    from extensions.validators import EXCEL, PDF, FileTypeValidator, PdfFileValidator

    file = serializers.FileField(validators=[PdfFileValidator()])
    file_name = serializers.CharField(validators=[FileTypeValidator([PDF, EXCEL])])
"""

from __future__ import annotations

import os
import zipfile
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import IO

from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible
from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _

from .file_name import FileNameValidator

# A sniffer gets ``head`` (the first bytes) and the seekable file itself, for formats
# that need to read further (ZIP). It need not rewind; ``FileTypeValidator`` does.
Sniffer = Callable[[bytes, IO[bytes]], bool]

_PDF_MAGIC = b"%PDF-"
# OLE2 / Compound File Binary: Word 97–2003 (.doc), Excel 97–2003 (.xls).
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_ZIP_MAGIC = b"PK\x03\x04"
_TEXT_BOMS = (b"\xef\xbb\xbf", b"\xff\xfe", b"\xfe\xff")


def _starts_with(*signatures: bytes) -> Sniffer:
    def sniff(head: bytes, file: IO[bytes]) -> bool:
        return head.startswith(signatures)

    return sniff


def _is_ole(head: bytes, file: IO[bytes]) -> bool:
    # OLE does not say whether it is Word or Excel; the extension decides, the
    # signature only stops fakes.
    return head.startswith(_OLE_MAGIC)


def _is_webp(head: bytes, file: IO[bytes]) -> bool:
    return head[:4] == b"RIFF" and head[8:12] == b"WEBP"


def _is_text(head: bytes, file: IO[bytes]) -> bool:
    """
    Plain text: a Unicode BOM, or no NUL byte in the sample.

    UTF-8 is not required, since older Vietnamese files may use other encodings.
    A NUL byte is the clearest sign of a binary file (exe, image, zip…).
    """
    if not head:
        return True
    if head.startswith(_TEXT_BOMS):
        return True
    return b"\x00" not in head


def _zip_with(member: str) -> Sniffer:
    """Office Open XML (.docx/.xlsx) is a ZIP; tell them apart by a characteristic member."""

    def sniff(head: bytes, file: IO[bytes]) -> bool:
        if not head.startswith(_ZIP_MAGIC):
            return False
        try:
            file.seek(0)
            with zipfile.ZipFile(file) as archive:
                names = set(archive.namelist())
        except zipfile.BadZipFile:
            return False
        return "[Content_Types].xml" in names and member in names

    return sniff


_FILE_TYPES: dict[str, FileType] = {}


def get_file_type(key: str) -> FileType:
    """Look up a declared ``FileType``; migrations rebuild validators through it."""
    return _FILE_TYPES[key]


@dataclass(frozen=True, eq=False)
class FileType:
    """
    A group of formats as users see it (e.g. "Word" = .doc + .docx).

    ``key`` must be unique; it is how a validator using this type is written
    into a migration.
    """

    key: str
    label: str | Promise
    sniffers: Mapping[str, Sniffer] = field(repr=False)

    def __post_init__(self):
        if self.key in _FILE_TYPES:
            raise ValueError(f"FileType {self.key!r} is already declared")
        _FILE_TYPES[self.key] = self

    @property
    def extensions(self) -> tuple[str, ...]:
        """Extensions with their dot, in lower case: ``(".doc", ".docx")``."""
        return tuple(self.sniffers)

    def describe(self) -> str:
        """``Word (.doc, .docx)``; a single extension equal to the label shows the label only."""
        label = str(self.label)
        if len(self.sniffers) == 1 and self.extensions[0] == f".{label.lower()}":
            return label
        return f"{label} ({', '.join(self.extensions)})"

    def deconstruct(self):
        return ("extensions.validators.file_type.get_file_type", [self.key], {})


def _find_sniffer(extension: str, file_types: Iterable[FileType]) -> Sniffer | None:
    """The sniffer for ``extension`` (``".pdf"``) among ``file_types``, or ``None`` if none accepts it."""
    return next((t.sniffers[extension] for t in file_types if extension in t.sniffers), None)


_is_jpeg = _starts_with(b"\xff\xd8\xff")

TEXT = FileType("text", "TXT", {".txt": _is_text})
PDF = FileType("pdf", "PDF", {".pdf": _starts_with(_PDF_MAGIC)})
WORD = FileType("word", "Word", {".doc": _is_ole, ".docx": _zip_with("word/document.xml")})
EXCEL = FileType("excel", "Excel", {".xls": _is_ole, ".xlsx": _zip_with("xl/workbook.xml")})
IMAGE = FileType(
    "image",
    _("Image"),
    {
        ".jpg": _is_jpeg,
        ".jpeg": _is_jpeg,
        ".png": _starts_with(b"\x89PNG\r\n\x1a\n"),
        ".gif": _starts_with(b"GIF87a", b"GIF89a"),
        ".webp": _is_webp,
        ".bmp": _starts_with(b"BM"),
    },
)
DOCUMENT_FILE_TYPES = (TEXT, PDF, WORD, EXCEL)


# Validation ------------------------------------------------------------------------------------------------------------

# Enough for every signature above and for the text sample.
_HEAD_SIZE = 8192


@deconstructible
class FileTypeValidator:
    """
    Validate a file's type against ``file_types``.

    ``value`` is either:

    * a file name (``str``): the name is checked (see ``FileNameValidator``) and
      its extension must belong to ``file_types``; nothing else can be checked;
    * a Django ``UploadedFile`` or another seekable file with ``.name``: as above,
      and its content must also match its extension. The file is rewound
      afterwards, so the save step reads it from the start.

    Pass ``file_types``, or subclass and set it on the class as the validators
    below do.
    """

    file_types: tuple[FileType, ...] | None = None
    type_message = _("Only these file types are accepted: %(file_types)s.")
    content_message = _(
        "The content of “%(name)s” does not match the %(extension)s format. The file may have been renamed or damaged."
    )

    def __init__(self, file_types: Iterable[FileType] | None = None, *, max_length: int = 255):
        if file_types is not None:
            self.file_types = tuple(file_types)
        if not self.file_types:
            raise ValueError("file_types must not be empty")
        self.max_length = max_length

    def __call__(self, value):
        is_name = isinstance(value, str)
        name = value if is_name else os.path.basename(getattr(value, "name", "") or "")
        FileNameValidator(max_length=self.max_length)(name)

        extension = os.path.splitext(name)[1].lower()
        sniffer = _find_sniffer(extension, self.file_types)
        if sniffer is None:
            raise ValidationError(
                self.type_message,
                code="invalid_type",
                params={"file_types": ", ".join(t.describe() for t in self.file_types)},
            )
        if is_name:
            return

        value.seek(0)
        try:
            head = value.read(_HEAD_SIZE)
            matches = sniffer(head, value)
        finally:
            value.seek(0)
        if not matches:
            raise ValidationError(
                self.content_message,
                code="invalid_content",
                params={"name": name, "extension": extension},
            )

    def __eq__(self, other):
        return type(other) is type(self) and self.file_types == other.file_types and self.max_length == other.max_length


class TextFileValidator(FileTypeValidator):
    file_types = (TEXT,)


class PdfFileValidator(FileTypeValidator):
    file_types = (PDF,)


class WordFileValidator(FileTypeValidator):
    file_types = (WORD,)


class ExcelFileValidator(FileTypeValidator):
    file_types = (EXCEL,)


class ImageFileValidator(FileTypeValidator):
    file_types = (IMAGE,)


class DocumentFileValidator(FileTypeValidator):
    file_types = DOCUMENT_FILE_TYPES
