from datetime import date

from app.domains.ideas.reference import (
    default_short_code,
    financial_year,
    reference_site_code,
)


def test_financial_year_runs_april_to_march() -> None:
    assert financial_year(date(2026, 12, 15)) == "2627"
    assert financial_year(date(2027, 3, 31)) == "2627"
    assert financial_year(date(2027, 4, 1)) == "2728"
    assert financial_year(date(2099, 6, 1)) == "9900"


def test_default_short_code_from_site_name() -> None:
    taken: set[str] = set()
    assert default_short_code("Ahmedabad", taken) == "AHM"
    assert default_short_code("Corporate Office", taken) == "CO"
    assert default_short_code("Ahmedabad Plant", taken) == "AP"
    assert default_short_code("Ahmedabad", taken) == "AHM2"
    assert default_short_code("", taken) == "SIT"


def test_reference_site_code() -> None:
    assert reference_site_code("IDEA-FY2627-AHM-0001") == "AHM"
    assert reference_site_code("IDEA-2026-5F94312F") is None
