import pytest

from underwriting.privacy.masking import Masker, MaskingFailed, party_names


def test_party_names_are_taken_without_role_words_or_addresses():
    names = party_names(
        [
            "Northvale Housing Development Authority, 12 Civic Centre Road, Ranchi 834001. Housing board.",
            "Principal and Contractor jointly",
            "Contractor",
            "Apex Erectors and Engineers",
        ]
    )
    assert "Northvale Housing Development Authority" in names
    assert "Apex Erectors and Engineers" in names
    assert not any(name.casefold() in ("contractor", "principal and contractor jointly") for name in names)
    # Longest first, so a full name with its address is replaced before the short form inside it.
    assert names == sorted(names, key=len, reverse=True)


def test_names_and_contact_details_become_placeholders_and_come_back():
    masker = Masker(party_names(["Rivergate Infrastructure Pvt Ltd, 14 Canal Road, Pune 411001"]))
    text = (
        "Rivergate  Infrastructure Pvt Ltd will build the tower. Contact site@rivergate.example or 98765 43210. "
        "GSTIN 27ABCDE1234F1Z5, PAN ABCDE1234F. Contract price Rs. 45,00,00,000 at Ranchi 835205."
    )
    masked = masker.mask_or_fail(text)
    assert "Rivergate" not in masked
    assert "site@rivergate.example" not in masked
    assert "98765 43210" not in masked
    assert "27ABCDE1234F1Z5" not in masked and "ABCDE1234F" not in masked
    assert "[PARTY_1]" in masked and "[EMAIL_1]" in masked and "[PHONE_1]" in masked
    # Figures and the pincode are needed for the work and are left alone.
    assert "45,00,00,000" in masked and "835205" in masked
    restored = masker.unmask(masked)
    assert "site@rivergate.example" in restored and "98765 43210" in restored
    assert "Rivergate Infrastructure Pvt Ltd" in restored
    assert masker.replaced == {"PARTY": 1, "EMAIL": 1, "GSTIN": 1, "PAN": 1, "PHONE": 1}


def test_the_same_name_always_gets_the_same_placeholder():
    masker = Masker(["Eastbrook Gases Ltd"])
    first = masker.mask("Eastbrook Gases Ltd owns the plant.")
    second = masker.mask("The principal is EASTBROOK GASES LTD.")
    assert first.startswith("[PARTY_1]")
    assert "[PARTY_1]" in second and "[PARTY_2]" not in second


def test_a_name_that_survives_masking_stops_the_send():
    class Broken(Masker):
        def mask(self, text: str) -> str:
            return text

    with pytest.raises(MaskingFailed):
        Broken(["Eastbrook Gases Ltd"]).mask_or_fail("Eastbrook Gases Ltd owns the plant.")
    assert Masker([]).mask_or_fail("No names here.") == "No names here."
