from contextlib import closing
from io import BytesIO
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook

HEADERS = ("Week", "Title", "Topics", "Practicals")
MAX_UPLOAD = 1024 * 1024


def read_weeks(content, validate):
    try:
        return _read_sheet(content, validate)
    except (BadZipFile, ParseError, KeyError, OSError, TypeError, IndexError, OverflowError, EOFError) as exc:
        raise ValueError("Choose a valid .xlsx workbook.") from exc


def _read_sheet(content, validate):
    with ZipFile(BytesIO(content)) as archive:
        if sum(item.file_size for item in archive.infolist()) > 8 * MAX_UPLOAD:
            raise ValueError("The expanded workbook exceeds 8 MiB.")
    workbook = load_workbook(BytesIO(content), read_only=True, keep_links=False)
    with closing(workbook):
        if not workbook.worksheets:
            raise ValueError("The workbook has no worksheet.")
        sheet = workbook.worksheets[0]
        sheet.reset_dimensions()
        rows = sheet.iter_rows(max_col=4, values_only=True)
        header = next(rows, ())
        if tuple(str(cell).strip().lower() for cell in header) != tuple(key.lower() for key in HEADERS):
            raise ValueError("Use Week, Title, Topics, Practicals in the first four columns of row 1.")
        entries = {}
        for row, (number, title, topics, labs) in enumerate(rows, start=2):
            if row > 2000:
                raise ValueError("Use at most 2,000 worksheet rows.")
            if all(value is None for value in (number, title, topics, labs)):
                continue
            week = str(number).strip().lower().removeprefix("week ").strip()
            if not week.isascii() or not week.isdecimal() or len(week) > 3 or not 1 <= int(week) <= 999:
                raise ValueError(f"Row {row}: enter a week number from 1 to 999.")
            week = int(week)
            if week in entries:
                raise ValueError(f"Row {row}: week {week} appears twice.")
            try:
                entries[week] = validate(dict(title=title, topics=topics or "", labs=labs or ""))
            except ValueError as exc:
                raise ValueError(f"Row {row}: {exc}") from exc
        if not entries:
            raise ValueError("Add at least one week below the headers.")
        return [(week, *values) for week, values in entries.items()]
