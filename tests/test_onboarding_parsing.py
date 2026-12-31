import pytest

from src.services.onboarding import OnboardingService


@pytest.mark.parametrize(
    ("in_file", "stored"),
    [("317752.0", "317752"), ("317752", "317752"), ("007752", "007752"), ("IPPIS1.0", "IPPIS1.0")],
)
def test_ippis_number_is_read_as_text(in_file: str, stored: str) -> None:
    content = f"ippis_number\n{in_file}\n".encode()

    records = OnboardingService(None, None).parse_file_records(content, "staff.csv")

    assert records[0]["ippis_number"] == stored
