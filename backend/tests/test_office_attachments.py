import asyncio
import io
import zipfile
from pathlib import Path

import pytest
from openpyxl import Workbook

from app.core.config import get_settings
from app.domains.files.controllers import (
    PPTX_TYPE,
    XLSX_TYPE,
    _accepted_types,
    _convert_to_pdf,
    _detect_type,
    _office_type,
    office_converter,
)


def _package(*names: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as package:
        for name in ("[Content_Types].xml", *names):
            package.writestr(name, "<x/>")
    return buffer.getvalue()


def _xlsx() -> bytes:
    workbook = Workbook()
    workbook.active.append(["Saving", 1200])
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _write(tmp_path: Path, body: bytes) -> Path:
    path = tmp_path / "original"
    path.write_bytes(body)
    return path


def test_real_workbook_is_detected_as_xlsx(tmp_path: Path) -> None:
    body = _xlsx()
    assert _detect_type(body[:16]) == "application/zip"
    assert _office_type(_write(tmp_path, body)) == XLSX_TYPE


def test_presentation_package_is_detected_as_pptx(tmp_path: Path) -> None:
    assert _office_type(_write(tmp_path, _package("ppt/presentation.xml"))) == PPTX_TYPE


@pytest.mark.parametrize(
    "body",
    [
        _package("word/document.xml"),  # a Word file is not accepted
        _package("xl/workbook.xml", "xl/vbaProject.bin"),  # macro workbook renamed to .xlsx
        b"PK\x03\x04 not really a zip",
    ],
)
def test_other_zips_are_refused(tmp_path: Path, body: bytes) -> None:
    assert _office_type(_write(tmp_path, body)) is None


def test_only_powerpoint_needs_the_converter(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings().model_copy(update={"office_converter_path": "/nonexistent/soffice"})
    assert office_converter(settings) is None
    # Excel is downloaded as uploaded, so it never waits on LibreOffice.
    assert XLSX_TYPE in _accepted_types(None, settings)
    assert PPTX_TYPE not in _accepted_types(None, settings)
    monkeypatch.setattr("app.domains.files.controllers.office_converter", lambda _: "/bin/soffice")
    assert {XLSX_TYPE, PPTX_TYPE} <= set(_accepted_types(None, settings))


@pytest.mark.skipif(office_converter(get_settings()) is None, reason="LibreOffice not installed")
def test_workbook_converts_to_pdf(tmp_path: Path) -> None:
    converter = office_converter(get_settings())
    assert converter is not None
    pdf = asyncio.run(_convert_to_pdf(converter, _write(tmp_path, _xlsx()), "xlsx"))
    assert pdf is not None and pdf.read_bytes().startswith(b"%PDF-")
