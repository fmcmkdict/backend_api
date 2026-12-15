"""Split a consolidated payroll PDF by copying original pages.

Text is read only to find the IPPIS number that starts each payslip. The
pages themselves are copied with pypdf, so fonts, tables, and graphics stay
as they were. Scanned image-only PDFs are not supported.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from io import BytesIO

from pypdf import PdfReader, PdfWriter
from pypdf.errors import PdfReadError

from src.payslips.constants import (
    GROUP_DUPLICATE,
    GROUP_PREAMBLE,
    PAYSLIP_GENERATED,
    PAYSLIP_UNMATCHED,
)

# 5 to 12 digits after spaces are removed. The pattern itself is looser so
# "IPPIS NO: 123 456" still matches before we normalise.
_MIN_DIGITS = 5
_MAX_DIGITS = 12


class PdfRejected(Exception):
    """The file cannot be accepted. ``code`` is a stable machine value."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass
class PageGroup:
    """A run of original pages that belong together. Pages are 1-based."""

    page_start: int
    page_end: int
    ippis_number: str | None
    indexes: list[int] = field(default_factory=list)


@dataclass
class PayslipDraft:
    ippis_number: str
    user_id: int | None
    page_start: int
    page_end: int
    indexes: list[int]
    status: str
    sha256: str | None = None
    file_size: int | None = None


@dataclass
class IssueDraft:
    page_start: int
    page_end: int
    extracted_ippis: str | None
    reason: str
    indexes: list[int]


@dataclass
class SplitDocument:
    page_count: int
    payslips: list[PayslipDraft]
    issues: list[IssueDraft]


def compile_pattern(pattern: str) -> re.Pattern[str]:
    try:
        return re.compile(pattern, re.IGNORECASE)
    except re.error as exc:
        raise PdfRejected("BAD_PATTERN", "The IPPIS pattern is not a valid regular expression.") from exc


def normalise_ippis(raw: str) -> str | None:
    digits = re.sub(r"\s+", "", raw)
    if not digits.isdigit() or not _MIN_DIGITS <= len(digits) <= _MAX_DIGITS:
        return None
    return digits


def ippis_on_page(text: str, pattern: re.Pattern[str]) -> str | None:
    """Return the first valid IPPIS on a page, or None."""
    for match in pattern.finditer(text or ""):
        number = normalise_ippis(match.group(1))
        if number is not None:
            return number
    return None


def _reader(data: bytes) -> PdfReader:
    if not data.startswith(b"%PDF"):
        raise PdfRejected("NOT_PDF", "The file is not a PDF.")
    try:
        reader = PdfReader(BytesIO(data))
    except PdfReadError as exc:
        raise PdfRejected("INVALID_PDF", "The PDF could not be read.") from exc
    if reader.is_encrypted:
        raise PdfRejected(
            "ENCRYPTED",
            "Password-protected PDFs are not accepted. Upload an unprotected file.",
        )
    return reader


def validate_pdf(data: bytes, *, max_pages: int) -> int:
    """Check structure, encryption, and page count. Returns the page count."""
    if max_pages < 1:
        raise PdfRejected("TOO_MANY_PAGES", "The page limit is not configured.")
    reader = _reader(data)
    page_count = len(reader.pages)
    if page_count < 1:
        raise PdfRejected("EMPTY", "The PDF has no pages.")
    if page_count > max_pages:
        raise PdfRejected(
            "TOO_MANY_PAGES",
            f"The PDF has {page_count} pages, which is over the limit of {max_pages}.",
        )
    return page_count


def find_groups(data: bytes, pattern: re.Pattern[str], *, max_pages: int) -> tuple[int, list[PageGroup]]:
    """Group pages into payslips.

    A new, different IPPIS starts another staff member. The same IPPIS repeated
    on the following pages is a continuation (a header that repeats), not a
    second payslip. Pages before the first IPPIS are one preamble group.
    """
    reader = _reader(data)
    page_count = len(reader.pages)
    if page_count < 1:
        raise PdfRejected("EMPTY", "The PDF has no pages.")
    if page_count > max_pages:
        raise PdfRejected(
            "TOO_MANY_PAGES",
            f"The PDF has {page_count} pages, which is over the limit of {max_pages}.",
        )

    groups: list[PageGroup] = []
    current: PageGroup | None = None
    preamble: list[int] = []

    for index, page in enumerate(reader.pages):
        try:
            text = page.extract_text() or ""
        except Exception as exc:
            raise PdfRejected("UNREADABLE_PAGE", f"Page {index + 1} could not be read.") from exc
        found = ippis_on_page(text, pattern)
        if found is None:
            if current is None:
                preamble.append(index)
            else:
                current.indexes.append(index)
                current.page_end = index + 1
            continue
        if current is not None and current.ippis_number == found:
            current.indexes.append(index)
            current.page_end = index + 1
            continue
        if current is not None:
            groups.append(current)
        current = PageGroup(
            page_start=index + 1,
            page_end=index + 1,
            ippis_number=found,
            indexes=[index],
        )

    if current is not None:
        groups.append(current)
    if preamble:
        groups.insert(
            0,
            PageGroup(
                page_start=preamble[0] + 1,
                page_end=preamble[-1] + 1,
                ippis_number=None,
                indexes=preamble,
            ),
        )
    return page_count, groups


def classify_groups(
    groups: list[PageGroup],
    users_by_ippis: dict[str, int],
) -> tuple[list[PayslipDraft], list[IssueDraft]]:
    """Turn page groups into payslip rows and review issues.

    An IPPIS that appears in more than one group is not assigned to anyone.
    Both runs stay as open issues so a reviewer chooses which pages to keep.
    """
    counts: dict[str, int] = {}
    for group in groups:
        if group.ippis_number:
            counts[group.ippis_number] = counts.get(group.ippis_number, 0) + 1

    payslips: list[PayslipDraft] = []
    issues: list[IssueDraft] = []
    for group in groups:
        if group.ippis_number is None:
            issues.append(
                IssueDraft(
                    page_start=group.page_start,
                    page_end=group.page_end,
                    extracted_ippis=None,
                    reason=GROUP_PREAMBLE,
                    indexes=list(group.indexes),
                )
            )
            continue
        if counts[group.ippis_number] > 1:
            issues.append(
                IssueDraft(
                    page_start=group.page_start,
                    page_end=group.page_end,
                    extracted_ippis=group.ippis_number,
                    reason=GROUP_DUPLICATE,
                    indexes=list(group.indexes),
                )
            )
            continue
        user_id = users_by_ippis.get(group.ippis_number)
        payslips.append(
            PayslipDraft(
                ippis_number=group.ippis_number,
                user_id=user_id,
                page_start=group.page_start,
                page_end=group.page_end,
                indexes=list(group.indexes),
                status=PAYSLIP_GENERATED if user_id is not None else PAYSLIP_UNMATCHED,
            )
        )
    return payslips, issues


def copy_pages(data: bytes, indexes: list[int]) -> bytes:
    """Copy the given 0-based page indexes into a new PDF."""
    if not indexes:
        raise PdfRejected("EMPTY", "There are no pages to copy.")
    reader = _reader(data)
    writer = PdfWriter()
    for index in indexes:
        if index < 0 or index >= len(reader.pages):
            raise PdfRejected("BAD_RANGE", "A payslip page is outside the document.")
        writer.add_page(reader.pages[index])
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def hash_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def split_document(
    data: bytes,
    *,
    pattern: str,
    max_pages: int,
    users_by_ippis: dict[str, int],
) -> SplitDocument:
    """Find payslips and hash each generated file. Bytes are discarded here.

    The upload task rebuilds a payslip from the source and checks this hash,
    so a later change to the source file is detected.
    """
    compiled = compile_pattern(pattern)
    page_count, groups = find_groups(data, compiled, max_pages=max_pages)
    payslips, issues = classify_groups(groups, users_by_ippis)
    for draft in payslips:
        rendered = copy_pages(data, draft.indexes)
        draft.sha256 = hash_bytes(rendered)
        draft.file_size = len(rendered)
    return SplitDocument(page_count=page_count, payslips=payslips, issues=issues)
