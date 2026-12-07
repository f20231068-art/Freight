import pytest

from app.rules import charge_types as ct


@pytest.mark.parametrize(
    "description,expected",
    [
        ("Linehaul Chicago to Dallas", "base_rate"),
        ("LH CHI-DAL", "base_rate"),
        ("Fuel surcharge 18%", "fuel_surcharge"),
        ("Fuel surcharges", "fuel_surcharge"),
        ("Diesel, 400 gal", "fuel"),
        ("Detention 3 hrs", "detention"),
        ("Pallet storage", "storage"),
        ("Sales tax", "tax"),
        ("Accessorials", "unspecified_accessorial"),
        ("Office chairs", "other"),
    ],
)
def test_classify(description, expected):
    assert ct.classify(description) == expected


@pytest.mark.parametrize(
    "a,b,differs",
    [
        ("Linehaul Chicago to Dallas", "LH CHI-DAL", False),
        ("Linehaul to Dallas from Chicago", "Linehaul Chicago to Dallas", False),
        ("Linehaul Dallas to Chicago", "Linehaul Chicago to Dallas", True),
        ("Linehaul to Chicago from Dallas", "Linehaul Chicago to Dallas", True),
        ("Sea freight SAV to EWR", "Ocean freight SAV to EWR", False),
        ("Linehaul SEA-DEN", "Linehaul Seattle to Denver", False),
    ],
)
def test_routes_between_known_cities(a, b, differs):
    assert ct.different_route(a, b) is differs


@pytest.mark.parametrize(
    "a,b,is_reversed",
    [
        ("Linehaul Fresno-Toledo", "Linehaul Toledo-Fresno", True),
        ("Linehaul Fresno to Toledo", "Linehaul Toledo-Fresno", True),
        ("Linehaul Toledo-Fresno", "Linehaul Toledo to Fresno", False),
        ("Linehaul to Fresno from Toledo", "Linehaul Toledo to Fresno", False),
    ],
)
def test_reversed_routes_between_other_places(a, b, is_reversed):
    assert ct.reversed_direction(a, b) is is_reversed
