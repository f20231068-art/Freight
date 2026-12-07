import pytest

from app.rules.vendor import KnownVendor, match_vendor

ACME = KnownVendor("V1", "Acme Trucking LLC", ("Acme Truck Lines",), mc_number="MC-123456")
APEX = KnownVendor("V2", "Apex Freight Inc.", usdot_number="7654321")
VENDORS = (ACME, APEX)


@pytest.mark.parametrize(
    "name,method",
    [
        ("Acme Trucking LLC", "name"),
        ("ACME TRUCKING", "name"),
        ("Acme Truck Lines, Inc.", "alias"),
        ("Acme Truckng", "similar_name"),
    ],
)
def test_company_name_variants(name, method):
    match = match_vendor(VENDORS, name)
    assert (match.vendor_id, match.method) == ("V1", method)
    assert match.suggest_alias is (method == "similar_name")


def test_registration_numbers_beat_the_name():
    assert match_vendor(VENDORS, "Apex Freight", mc_number="123456").vendor_id == "V1"
    assert match_vendor(VENDORS, "Unknown", usdot_number="USDOT 7654321").vendor_id == "V2"


@pytest.mark.parametrize("name", ["Zenith Logistics", "", None, "Acme"])
def test_no_match(name):
    assert match_vendor(VENDORS, name) is None


def test_two_companies_with_the_same_name_are_never_guessed_between():
    twins = (ACME, KnownVendor("V3", "Acme Trucking Co"))
    assert match_vendor(twins, "Acme Trucking") is None
