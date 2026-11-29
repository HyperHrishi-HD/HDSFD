"""Isolated upload -> normalized import framework for School Connect.

The existing importer consumes exactly two things: an ``import_format`` of
``ics`` or ``csv``, and the raw text for that format. This module is the only
new seam in front of it. It detects an uploaded file's real type and, for the
formats the old importer cannot read itself (PDF, DOCX, plain text), converts
the document into the same CSV structure the old importer already accepts.

CSV and ICS uploads are returned byte-for-byte untouched, so every existing
import path keeps its exact previous behaviour. Nothing here writes to the
database, touches auth, or changes the parser/persistence code.

pypdf is shipped as ``vendor/pypdf.zip`` because PythonAnywhere has no pip step
in the deploy. The zip also carries typing_extensions for Python 3.10.
"""

import csv
import io
import os
import re
import sys
import zipfile
from datetime import datetime

MAX_IMPORT_BYTES = 1_500_000
SUPPORTED_SOURCE_FORMATS = ("csv", "ics", "pdf", "txt", "docx")
UNSUPPORTED_MESSAGE = (
    "Unsupported file type. Upload a PDF, CSV, ICS, TXT or DOCX file."
)

_VENDOR_ZIP = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "vendor",
    "pypdf.zip",
)
if os.path.exists(_VENDOR_ZIP) and _VENDOR_ZIP not in sys.path:
    # A local checkout may also have pypdf installed normally; the shipped copy
    # is the one production uses, so put it first.
    sys.path.insert(0, _VENDOR_ZIP)

try:  # pragma: no cover - exercised by the live import test
    from pypdf import PdfReader
except Exception:  # pragma: no cover - a missing bundle must not break the app
    PdfReader = None


MONTHS = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

MONTH_WORD = (
    r"(January|February|March|April|May|June|July|August|September|"
    r"October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|"
    r"Oct|Nov|Dec)"
)

DATE_PATTERNS = (
    # 2026-12-10 / 2026/12/10
    (re.compile(r"\b(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})\b"), "ymd"),
    # 12/10/2026 and 12/10/26 (US school exports)
    (re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})\b"), "mdy"),
    # 12-10-2026
    (re.compile(r"\b(\d{1,2})-(\d{1,2})-(\d{4})\b"), "mdy"),
    # December 10, 2026 / Dec. 10 2026
    (re.compile(r"\b" + MONTH_WORD + r"\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b", re.I), "mdy_name"),
    # 10 December 2026
    (re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+" + MONTH_WORD + r"\.?,?\s+(\d{4})\b", re.I), "dmy_name"),
)

TIME_PATTERN = re.compile(r"\b(\d{1,2}):(\d{2})\s*([AaPp][Mm])?\b")
HOUR_PATTERN = re.compile(r"\b(\d{1,2})\s*([AaPp][Mm])\b")

DATE_HEADER_WORDS = {
    "date", "dates", "due", "due_date", "due date", "deadline", "start",
    "start_date", "start date", "end", "end_date", "end date", "when",
    "assigned", "assigned_date",
}
TITLE_HEADER_WORDS = {
    "title", "assignment", "assignments", "task", "tasks", "event", "events",
    "name", "subject", "description", "details", "item", "activity",
    "homework", "class", "course", "course_name",
}
COURSE_HEADER_WORDS = {"course", "class", "subject", "course_name"}
LOCATION_HEADER_WORDS = {"location", "room", "place"}
ASSIGNMENT_WORDS = re.compile(
    r"\b(assignment|homework|worksheet|project|quiz|test|exam|essay|reading|"
    r"lab|report|presentation|study|review|chapter|problem set|due)\b",
    re.I,
)
PAGE_JUNK = re.compile(
    r"^(page\s*)?\d+(\s*(of|/)\s*\d+)?$|^[-—_=]{2,}$|^copyright\b|^all rights reserved$",
    re.I,
)
LEADING_JUNK = re.compile(r"^[\s•·●○◦▪▫■□*\-–—:;,.|]+")
TRAILING_JUNK = re.compile(r"[\s•·●○◦▪▫■□*\-–—:;,.|]+$")


def _fail(message):
    raise ValueError(message)


def _check_size(data):
    if data is None:
        _fail("Import file is empty.")
    raw = data if isinstance(data, bytes) else str(data).encode("utf-8")
    if not raw:
        _fail("Import file is empty.")
    if len(raw) > MAX_IMPORT_BYTES:
        _fail("Import file is too large (max 1.5 MB).")


def detect_source_format(filename, data):
    """Return one of the supported source formats, or raise a clear error."""
    name = str(filename or "").lower().strip()
    ext = name.rsplit(".", 1)[-1] if "." in name else ""
    head = data[:8] if isinstance(data, bytes) else b""
    sample = data[:8192] if isinstance(data, bytes) else str(data)[:8192].encode("utf-8")
    text_sample = sample.decode("utf-8", "ignore").lstrip("\ufeff")

    if head.startswith(b"%PDF-") or ext == "pdf":
        return "pdf"
    if head.startswith(b"PK") and ext == "docx":
        return "docx"
    if ext == "docx":
        return "docx"
    if "BEGIN:VCALENDAR" in text_sample.upper() or ext == "ics":
        return "ics"
    if ext in ("csv", "tsv"):
        return "csv"
    if ext in ("txt", "text"):
        return "txt"
    if ext in ("png", "jpg", "jpeg", "gif", "webp", "bmp", "heic",
               "zip", "xlsx", "xls", "pptx", "ppt", "doc", "mp3", "mp4",
               "mov", "wav", "avi", "exe", "dmg"):
        _fail(UNSUPPORTED_MESSAGE)
    raw_sample = sample[:1024]
    if b"\x00" in raw_sample:
        _fail(UNSUPPORTED_MESSAGE)
    non_text = sum(1 for byte in raw_sample if byte < 9 or (13 < byte < 32) or byte > 126)
    if raw_sample and non_text / len(raw_sample) > 0.10:
        _fail(UNSUPPORTED_MESSAGE)
    # An extensionless or oddly named text export is still safe to inspect.
    if text_sample.strip():
        return "txt"
    _fail(UNSUPPORTED_MESSAGE)


def convert_upload(filename, data):
    """Detect and normalize an uploaded file.

    Returns ``{"format", "content", "source_format", "records", "warnings"}``.
    ``format``/``content`` are exactly what the existing importer expects.
    """
    _check_size(data)
    source_format = detect_source_format(filename, data)

    if source_format in ("csv", "ics"):
        # Byte-for-byte pass-through: no new behaviour on existing formats.
        return {
            "format": source_format,
            "content": data,
            "source_format": source_format,
            "records": None,
            "warnings": [],
        }

    if source_format == "pdf":
        text = _extract_pdf_text(data)
        warnings = []
    elif source_format == "docx":
        text = _extract_docx_text(data)
        warnings = []
    else:
        text = _decode_text(data)
        warnings = []

    records = _records_from_text(text)
    if not records:
        _fail(
            "No assignments or events were found in this file. Check that it "
            "contains dates or task titles, or import a CSV instead."
        )
    content = _records_to_csv(records)
    if len(records) >= 1000:
        warnings.append("Only the first 1000 rows were imported.")
    return {
        "format": "csv",
        "content": content,
        "source_format": source_format,
        "records": len(records),
        "warnings": warnings,
    }


def _decode_text(data):
    if isinstance(data, str):
        return data.lstrip("\ufeff")
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    _fail("This text file is not readable. Save it as UTF-8 and try again.")


def _extract_pdf_text(data):
    if PdfReader is None:
        _fail(
            "PDF import is not available on this server yet. Export the file "
            "as CSV and import that instead."
        )
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                if reader.decrypt("") == 0:
                    _fail(
                        "This PDF is password-protected. Remove the password "
                        "and try again."
                    )
            except ValueError:
                _fail(
                    "This PDF is password-protected. Remove the password and "
                    "try again."
                )
        pages = []
        for page in reader.pages:
            text = ""
            try:
                text = page.extract_text(extraction_mode="layout") or ""
            except (TypeError, ValueError):
                text = ""
            if not text.strip():
                try:
                    text = page.extract_text() or ""
                except Exception:
                    text = ""
            if text.strip():
                pages.append(text)
    except ValueError:
        raise
    except Exception:
        _fail(
            "This PDF could not be read — it may be corrupt. Export it again "
            "or use CSV."
        )

    text = "\n".join(pages)
    if not text.strip():
        _fail(
            "This PDF has no selectable text (it looks scanned). Export it as "
            "CSV or use a text-based PDF."
        )
    return text


def _extract_docx_text(data):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            raw = archive.read("word/document.xml")
    except (KeyError, zipfile.BadZipFile, OSError):
        _fail("This DOCX file could not be read. Re-save it and try again.")
    xml = raw.decode("utf-8", "ignore")
    xml = re.sub(r"</w:p\s*>", "\n", xml, flags=re.I)
    xml = re.sub(r"</w:tc\s*>", "\t", xml, flags=re.I)
    xml = re.sub(r"<w:tab\s*/>", "\t", xml, flags=re.I)
    xml = re.sub(r"<[^>]+>", "", xml)
    text = (
        xml.replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
        .replace("&#39;", "'")
    )
    if not text.strip():
        _fail("This DOCX file contains no readable text.")
    return text


def _clean(value, limit=300):
    value = str(value or "").replace("\x00", " ")
    value = " ".join(value.split())
    return value[:limit].strip()


def _normalize_header(value):
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")


def _iso_date(year, month, day):
    try:
        return datetime(int(year), int(month), int(day)).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return None


def _find_date(text):
    """Find the first date in a line. Returns (start, end, iso) or None."""
    for pattern, kind in DATE_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        groups = match.groups()
        if kind == "ymd":
            iso = _iso_date(groups[0], groups[1], groups[2])
        elif kind == "mdy":
            year = groups[2]
            if len(str(year)) == 2:
                year = "20" + str(year)
            iso = _iso_date(year, groups[0], groups[1])
        elif kind == "mdy_name":
            iso = _iso_date(groups[2], MONTHS.get(groups[0].lower().rstrip(".")), groups[1])
        else:
            iso = _iso_date(groups[2], MONTHS.get(groups[1].lower().rstrip(".")), groups[0])
        if iso:
            return match.start(), match.end(), iso
    return None


def _find_time(text):
    match = TIME_PATTERN.search(text)
    if match:
        hour = int(match.group(1))
        minute = int(match.group(2))
        suffix = (match.group(3) or "").upper()
        if suffix == "PM" and hour < 12:
            hour += 12
        if suffix == "AM" and hour == 12:
            hour = 0
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return match.start(), match.end(), f"{hour:02d}:{minute:02d}"
    match = HOUR_PATTERN.search(text)
    if match:
        hour = int(match.group(1))
        suffix = match.group(2).upper()
        if suffix == "PM" and hour < 12:
            hour += 12
        if suffix == "AM" and hour == 12:
            hour = 0
        if 0 <= hour <= 23:
            return match.start(), match.end(), f"{hour:02d}:00"
    return None


def _strip_title(value):
    value = LEADING_JUNK.sub("", _clean(value, 240))
    value = TRAILING_JUNK.sub("", value)
    value = re.sub(r"^(due|deadline|date|start|end)\s*[:\-]\s*", "", value, flags=re.I)
    return _clean(value, 240)


def _split_cells(line):
    return [cell.strip() for cell in re.split(r"\t+|\s{2,}", line) if cell.strip()]


def _header_map(cells):
    normalized = [_normalize_header(cell) for cell in cells]
    mapping = {}
    date_hits = 0
    title_hits = 0
    for index, header in enumerate(normalized):
        if header in DATE_HEADER_WORDS or header.replace("_", " ") in DATE_HEADER_WORDS:
            mapping[header] = index
            date_hits += 1
        elif header in TITLE_HEADER_WORDS or header.replace("_", " ") in TITLE_HEADER_WORDS:
            mapping[header] = index
            title_hits += 1
        elif header in COURSE_HEADER_WORDS:
            mapping[header] = index
        elif header in LOCATION_HEADER_WORDS:
            mapping[header] = index
    if not mapping or (date_hits == 0 and title_hits == 0):
        return None
    if "title" not in mapping:
        for key in ("assignment", "assignments", "task", "tasks", "event", "events",
                    "name", "subject", "description", "details", "item", "activity",
                    "homework", "class", "course", "course_name"):
            if key in mapping:
                mapping["title"] = mapping[key]
                break
    if "title" not in mapping and date_hits:
        # A two-column table with a date header usually has the title first.
        mapping["title"] = 0
    if "due_date" not in mapping and "due" not in mapping:
        for key in ("date", "dates", "deadline"):
            if key in mapping:
                mapping["due_date"] = mapping[key]
                break
    if "start_date" not in mapping and "start" in mapping:
        mapping["start_date"] = mapping["start"]
    if "end_date" not in mapping and "end" in mapping:
        mapping["end_date"] = mapping["end"]
    return mapping if "title" in mapping else None


def _cell(mapping, cells, *names):
    for name in names:
        index = mapping.get(name)
        if index is not None and 0 <= index < len(cells):
            value = _clean(cells[index], 300)
            if value:
                return value
    return ""


def _table_records(lines):
    for index, line in enumerate(lines):
        cells = _split_cells(line)
        if len(cells) < 2:
            continue
        mapping = _header_map(cells)
        if not mapping:
            continue
        records = []
        column_count = len(cells)
        for row_line in lines[index + 1:]:
            if PAGE_JUNK.match(row_line) or not row_line.strip():
                continue
            row = _split_cells(row_line)
            if len(row) < 2:
                if records:
                    break
                continue
            if _header_map(row):
                break
            title = _cell(mapping, row, "title", "assignment", "task", "event",
                          "name", "subject", "description", "details", "item",
                          "activity", "homework", "class", "course", "course_name")
            if not title:
                continue
            due_raw = _cell(mapping, row, "due_date", "due", "date", "dates",
                            "deadline", "assigned_date", "assigned")
            start_raw = _cell(mapping, row, "start_date", "start")
            end_raw = _cell(mapping, row, "end_date", "end")
            due = _normalize_date_value(due_raw)
            start = _normalize_date_value(start_raw)
            end = _normalize_date_value(end_raw)
            records.append({
                "title": title,
                "description": _cell(mapping, row, "description", "details"),
                "course": _cell(mapping, row, "course", "class", "subject", "course_name"),
                "due_date": due if not start else "",
                "start_date": start,
                "end_date": end,
                "location": _cell(mapping, row, "location", "room", "place"),
                "status": "active",
            })
            if len(records) >= 1000:
                break
        if records:
            return records
    return []


def _normalize_date_value(value):
    value = _clean(value, 120)
    if not value:
        return ""
    found = _find_date(value)
    if not found:
        return value
    iso = found[2]
    time_found = _find_time(value)
    if time_found:
        return f"{iso}T{time_found[2]}"
    return iso


def _line_records(lines):
    records = []
    dated = [line for line in lines if _find_date(line)]
    allow_title_only = bool(dated) or any(ASSIGNMENT_WORDS.search(line) for line in lines)

    for index, line in enumerate(lines):
        if PAGE_JUNK.match(line) or len(line) < 3:
            continue
        found = _find_date(line)
        if found:
            start, end, iso = found
            title = _strip_title(line[:start] + " " + line[end:])
            time_found = _find_time(title)
            date_value = iso
            if time_found:
                date_value = f"{iso}T{time_found[2]}"
                title = _strip_title(title[:time_found[0]] + " " + title[time_found[1]:])
            if not title:
                # A table often puts the label on the line above the date row.
                for neighbour in (index + 1, index - 1):
                    if 0 <= neighbour < len(lines):
                        candidate = lines[neighbour]
                        if candidate and not _find_date(candidate) and not PAGE_JUNK.match(candidate):
                            title = _strip_title(candidate)
                            break
            if not title:
                continue
            records.append({
                "title": title,
                "description": "",
                "course": "",
                "due_date": date_value,
                "start_date": "",
                "end_date": "",
                "location": "",
                "status": "active",
            })
            continue

        if not allow_title_only:
            continue
        title = _strip_title(line)
        if len(title) < 3 or len(title) > 180:
            continue
        if re.match(r"^[a-z]", title):
            continue
        if ASSIGNMENT_WORDS.search(title) or re.match(
            r"^(math|english|science|history|biology|chemistry|physics|spanish|"
            r"french|art|music|computer|social|civics|geography|algebra|geometry|"
            r"calculus|literature|writing|reading)\b",
            title,
            re.I,
        ):
            records.append({
                "title": title,
                "description": "",
                "course": "",
                "due_date": "",
                "start_date": "",
                "end_date": "",
                "location": "",
                "status": "active",
            })

    # Deduplicate exact title/date pairs.
    seen = set()
    unique = []
    for record in records:
        key = (record["title"].lower(), record["due_date"], record["start_date"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(record)
    return unique[:1000]


def _records_from_text(text):
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n")
    lines = []
    for raw in text.split("\n"):
        line = raw.replace("\u00a0", " ").rstrip()
        if not line.strip():
            continue
        line = re.sub(r"[ \t]+$", "", line)
        lines.append(line)
    if not lines:
        return []
    table = _table_records(lines)
    if table:
        return table
    return _line_records(lines)


def _records_to_csv(records):
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow([
        "title", "description", "course", "due_date", "start_date",
        "end_date", "location", "status",
    ])
    for record in records:
        writer.writerow([
            record.get("title", ""),
            record.get("description", ""),
            record.get("course", ""),
            record.get("due_date", ""),
            record.get("start_date", ""),
            record.get("end_date", ""),
            record.get("location", ""),
            record.get("status", "active"),
        ])
    return output.getvalue()
