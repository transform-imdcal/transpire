"""Read an HR employee report (xlsx or csv) into normalised, hashed rows.

Headers are matched by normalised name (spaces collapsed, case ignored), never by position:
the source system pads some headers with double spaces. Each source can pin a column mapping
(canonical field -> header); without one the usual header names are recognised.

IDs are read as text so leading zeros survive, numeric cells such as ``350395.0`` become
``350395``, and letters are upper-cased so ``du1019`` and ``DU1019`` are the same employee.
"""

import csv
import fnmatch
import hashlib
import io
import json
import re
from dataclasses import asdict, dataclass, field

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_ROWS = 50_000
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# canonical field -> accepted normalised header names
HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "employee_id": ("username", "user id", "employee id", "employee code"),
    "first_name": ("first name",),
    "middle_name": ("middle name",),
    "last_name": ("last name",),
    "location": ("location name", "location"),
    "department": ("department name", "department"),
    "sub_department": ("sub-department name", "sub department name", "sub-department"),
    "email": (
        "business email information email address",
        "business email",
        "email address",
        "email",
    ),
    "manager_employee_id": ("manager user sys id", "manager user id", "manager id"),
    "hod_employee_id": ("hod job relationships user id", "hod user id", "hod id"),
    "manager_name": ("manager", "manager name", "reporting manager name"),
    "hod_name": ("hod job relationships name", "hod name"),
}
FIELD_LABELS: dict[str, str] = {
    "employee_id": "Employee ID",
    "email": "Email",
    "first_name": "First name",
    "middle_name": "Middle name",
    "last_name": "Last name",
    "location": "Location",
    "department": "Department",
    "sub_department": "Sub-department",
    "manager_employee_id": "Reporting manager ID",
    "manager_name": "Reporting manager name",
    "hod_employee_id": "HoD ID",
    "hod_name": "HoD name",
}
REQUIRED_FIELDS = ("employee_id", "email")
ID_FIELDS = ("employee_id", "manager_employee_id", "hod_employee_id")
HASHED_FIELDS = (
    "first_name",
    "middle_name",
    "last_name",
    "email",
    "location",
    "department",
    "sub_department",
    "manager_employee_id",
    "hod_employee_id",
    "manager_name",
    "hod_name",
)


class ReportFormatError(ValueError):
    """The file cannot be read as an HR report at all."""


class ColumnsChangedError(ReportFormatError):
    """The file's headers no longer match the source's saved column mapping."""


@dataclass
class EmployeeRow:
    line: int
    employee_id: str
    first_name: str = ""
    middle_name: str = ""
    last_name: str = ""
    email: str | None = None
    location: str = ""
    department: str = ""
    sub_department: str = ""
    manager_employee_id: str | None = None
    hod_employee_id: str | None = None
    manager_name: str = ""
    hod_name: str = ""
    row_hash: str = ""

    @property
    def own_name(self) -> str:
        """The name in the row itself; empty when the file carries no name for them."""
        return " ".join(part for part in (self.first_name, self.last_name) if part)

    @property
    def display_name(self) -> str:
        return self.own_name or self.employee_id

    def fingerprint(self) -> str:
        payload = {name: getattr(self, name) for name in HASHED_FIELDS}
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


@dataclass
class RowIssue:
    line: int
    employee_id: str | None
    severity: str  # "error" drops the row, "warning" keeps it
    message: str


@dataclass
class ParsedReport:
    rows: list[EmployeeRow] = field(default_factory=list)
    issues: list[RowIssue] = field(default_factory=list)
    # Normalised headers of the file, the fingerprint of them, and the mapping used.
    headers: list[str] = field(default_factory=list)
    fingerprint: str = ""
    mapping: dict[str, str] = field(default_factory=dict)

    def issue_dicts(self) -> list[dict[str, object]]:
        return [asdict(issue) for issue in self.issues]


def normalise_header(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()


def clean_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return re.sub(r"\s+", " ", str(value)).strip()


def clean_id(value: object) -> str | None:
    text = clean_text(value)
    if re.fullmatch(r"\d+\.0+", text):
        text = text.split(".", 1)[0]
    return text.upper() or None


FILE_NAME_MATCHES = ("pattern", "exact")


def name_matches(file_name: str, rule: str | None, match: str = "pattern") -> bool:
    """Whether a file name fits a source's file-name rule, ignoring case.

    ``match`` is ``pattern`` (``*`` and ``?`` are wildcards) or ``exact`` (the name itself,
    taken literally). An empty rule accepts every name. A rule without an extension also
    matches the name without its extension, so ``HR_Master`` accepts ``HR_Master.xlsx``.
    """
    rule = (rule or "").strip().casefold()
    if not rule:
        return True
    name = file_name.rsplit("/", 1)[-1].casefold()
    stem = name.rsplit(".", 1)[0] if "." in name else name
    if match == "exact":
        return rule in (name, stem)
    return fnmatch.fnmatchcase(name, rule) or fnmatch.fnmatchcase(stem, rule)


def describe_rule(rule: str, match: str = "pattern") -> str:
    """``file name HR.xlsx`` or ``file name pattern HR_*``, for messages."""
    return f"file name {rule}" if match == "exact" else f"file name pattern {rule}"


def header_fingerprint(headers: list[str]) -> str:
    """Stable hash of a file's headers, whatever their order."""
    names = sorted(name for name in headers if name)
    return hashlib.sha256(json.dumps(names).encode()).hexdigest()


def suggest_mapping(headers: list[str]) -> dict[str, str]:
    """Canonical field -> normalised header, using the usual header names."""
    mapping: dict[str, str] = {}
    for field_name, aliases in HEADER_ALIASES.items():
        for alias in aliases:
            if alias in headers:
                mapping[field_name] = alias
                break
    return mapping


def validate_mapping(mapping: dict[str, str], headers: list[str]) -> dict[str, str]:
    """Clean an administrator's mapping against a sample file's headers."""
    cleaned: dict[str, str] = {}
    used: dict[str, str] = {}
    for field_name, header in mapping.items():
        if field_name not in HEADER_ALIASES:
            raise ValueError(f"Unknown field {field_name}.")
        name = normalise_header(header)
        if not name:
            continue
        if name not in headers:
            raise ValueError(f"The column '{header}' is not in the sample file.")
        if name in used:
            raise ValueError(
                f"'{header}' is mapped to both {FIELD_LABELS[used[name]]} and "
                f"{FIELD_LABELS[field_name]}."
            )
        used[name] = field_name
        cleaned[field_name] = name
    missing = [FIELD_LABELS[name] for name in REQUIRED_FIELDS if name not in cleaned]
    if missing:
        raise ValueError(f"Map these columns: {', '.join(missing)}.")
    return cleaned


def _rows_from_xlsx(content: bytes) -> list[list[object]]:
    from openpyxl import load_workbook

    try:
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as error:  # openpyxl raises many types for unreadable files
        raise ReportFormatError("The file is not a readable Excel workbook.") from error
    try:
        sheet = workbook.worksheets[0]
        rows: list[list[object]] = []
        for row in sheet.iter_rows(values_only=True):
            rows.append(list(row))
            if len(rows) > MAX_ROWS + 1:
                raise ReportFormatError(f"The file has more than {MAX_ROWS} rows.")
        return rows
    finally:
        workbook.close()


def _rows_from_csv(content: bytes) -> list[list[object]]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252", errors="replace")
    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) > MAX_ROWS + 1:
        raise ReportFormatError(f"The file has more than {MAX_ROWS} rows.")
    return rows


def _read_rows(content: bytes, file_name: str) -> list[list[object]]:
    if not content:
        raise ReportFormatError("The file is empty.")
    if len(content) > MAX_FILE_BYTES:
        raise ReportFormatError("The file is larger than 10 MB.")
    lowered = file_name.casefold()
    if lowered.endswith(".xlsx"):
        raw = _rows_from_xlsx(content)
    elif lowered.endswith(".csv"):
        raw = _rows_from_csv(content)
    else:
        raise ReportFormatError("Upload an .xlsx or .csv file.")

    raw = [row for row in raw if any(clean_text(cell) for cell in row)]
    if not raw:
        raise ReportFormatError("The file has no header row.")
    return raw


def read_headers(content: bytes, file_name: str) -> tuple[list[str], int]:
    """A sample file's normalised headers and how many data rows it has."""
    raw = _read_rows(content, file_name)
    return [normalise_header(cell) for cell in raw[0]], len(raw) - 1


def _columns(headers: list[str], mapping: dict[str, str] | None) -> dict[str, int]:
    if not mapping:
        mapping = suggest_mapping(headers)
        missing = [name for name in REQUIRED_FIELDS if name not in mapping]
        if missing:
            readable = ", ".join(HEADER_ALIASES[name][0].title() for name in missing)
            raise ReportFormatError(f"Required columns are missing: {readable}.")
        return {field_name: headers.index(header) for field_name, header in mapping.items()}
    gone = [header for header in mapping.values() if header not in headers]
    if gone:
        raise ColumnsChangedError(
            "The columns in this file changed ("
            + ", ".join(f"'{name}'" for name in gone)
            + " not found). Review the column mapping for this source."
        )
    return {field_name: headers.index(header) for field_name, header in mapping.items()}


def parse_report(
    content: bytes, file_name: str, mapping: dict[str, str] | None = None
) -> ParsedReport:
    raw = _read_rows(content, file_name)
    headers = [normalise_header(cell) for cell in raw[0]]
    columns = _columns(headers, mapping)

    report = ParsedReport(
        headers=headers,
        fingerprint=header_fingerprint(headers),
        mapping={field_name: headers[index] for field_name, index in columns.items()},
    )
    seen_ids: set[str] = set()
    seen_emails: dict[str, str] = {}
    numeric_id_columns: set[str] = set()
    for offset, values in enumerate(raw[1:], start=2):

        def cell(name: str, values: list[object] = values) -> object:
            index = columns.get(name)
            return values[index] if index is not None and index < len(values) else None

        for id_field in ID_FIELDS:
            if isinstance(cell(id_field), int | float) and not isinstance(cell(id_field), bool):
                numeric_id_columns.add(id_field)
        employee_id = clean_id(cell("employee_id"))
        if not employee_id:
            report.issues.append(RowIssue(offset, None, "error", "Missing employee ID."))
            continue
        if employee_id in seen_ids:
            report.issues.append(
                RowIssue(offset, employee_id, "error", "Duplicate employee ID; first row kept.")
            )
            continue
        seen_ids.add(employee_id)
        row = EmployeeRow(
            line=offset,
            employee_id=employee_id,
            first_name=clean_text(cell("first_name")),
            middle_name=clean_text(cell("middle_name")),
            last_name=clean_text(cell("last_name")),
            location=clean_text(cell("location")),
            department=clean_text(cell("department")),
            sub_department=clean_text(cell("sub_department")),
            manager_employee_id=clean_id(cell("manager_employee_id")),
            hod_employee_id=clean_id(cell("hod_employee_id")),
            manager_name=clean_text(cell("manager_name")),
            hod_name=clean_text(cell("hod_name")),
        )
        email = clean_text(cell("email")).casefold()
        if email and not EMAIL_PATTERN.match(email):
            report.issues.append(
                RowIssue(offset, employee_id, "warning", f"Invalid email '{email}' ignored.")
            )
            email = ""
        if email and email in seen_emails:
            report.issues.append(
                RowIssue(
                    offset,
                    employee_id,
                    "warning",
                    f"Email also used by employee {seen_emails[email]}; ignored for this row.",
                )
            )
            email = ""
        if email:
            seen_emails[email] = employee_id
        row.email = email or None
        if row.manager_employee_id == employee_id:
            report.issues.append(
                RowIssue(offset, employee_id, "warning", "Listed as their own manager; ignored.")
            )
            row.manager_employee_id = None
            row.manager_name = ""
        if row.hod_employee_id == employee_id:
            # The head of department has no HoD above them.
            row.hod_employee_id = None
            row.hod_name = ""
        row.row_hash = row.fingerprint()
        report.rows.append(row)
    for id_field in sorted(numeric_id_columns):
        report.issues.insert(
            0,
            RowIssue(
                0,
                None,
                "warning",
                f"The {FIELD_LABELS[id_field]} column holds numbers, not text. If any ID "
                "starts with 0, the export has already dropped that 0 and it cannot be "
                "recovered here.",
            ),
        )
    return report
