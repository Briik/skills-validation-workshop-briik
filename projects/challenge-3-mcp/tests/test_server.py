"""Unit tests for the birthday tools. They call the Python functions directly, no MCP needed."""

from datetime import date

from birthday_mcp.server import calculate_birthday, generate_birthday, validate_birthday


def test_generate_is_in_range_and_repeatable():
    first = generate_birthday(seed=42)
    assert first == generate_birthday(seed=42)
    assert date.min <= date.fromisoformat(first["date"]) <= date.today()


def test_generate_without_seed_returns_a_valid_date():
    assert validate_birthday(generate_birthday()["date"])["valid"]


def test_calculate_forward_and_back():
    assert calculate_birthday("1990-01-02", 10_000)["date"] == "2017-05-20"
    assert calculate_birthday("2024-03-01", -1)["date"] == "2024-02-29"


def test_calculate_out_of_range():
    assert "error" in calculate_birthday("0001-01-01", -1)
    assert "error" in calculate_birthday("9999-12-31", 1)


def test_calculate_invalid_start():
    assert "error" in calculate_birthday("2023-02-29", 5)


def test_validate_leap_days():
    assert validate_birthday("2024-02-29")["valid"]
    assert not validate_birthday("2023-02-29")["valid"]
    assert not validate_birthday("1900-02-29")["valid"]  # century, not a leap year
    assert validate_birthday("2000-02-29")["valid"]  # divisible by 400, a leap year


def test_validate_normalises_other_iso_forms():
    assert validate_birthday("20240229")["date"] == "2024-02-29"
    assert validate_birthday(" 0476-09-04 ")["date"] == "0476-09-04"


def test_validate_rejects_garbage():
    for bad in ["2024-04-31", "2024-13-01", "not a date", ""]:
        result = validate_birthday(bad)
        assert not result["valid"] and result["reason"]
