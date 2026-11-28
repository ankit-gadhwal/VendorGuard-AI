"""Unit tests for country-specific tax ID, IBAN MOD-97, ABA routing, and entity matching."""

from app.services.validation import (
    entity_similarity,
    normalize_entity_name,
    validate_aba_routing,
    validate_iban,
    validate_tax_id_format,
)


def test_iban_mod97_validation():
    assert validate_iban("DE89370400440532013000")[0] is True
    assert validate_iban("GB29 NWBK 6016 1331 9268 19")[0] is True
    # Tampered check digit
    assert validate_iban("DE88370400440532013000")[0] is False
    # Wrong country length
    assert validate_iban("DE8937040044053201")[0] is False


def test_aba_routing_checksum():
    assert validate_aba_routing("021000021")[0] is True
    assert validate_aba_routing("021000022")[0] is False
    assert validate_aba_routing("12345")[0] is False


def test_country_tax_id_formats():
    assert validate_tax_id_format("US", "84-3920145", "EIN")[0] is True
    assert validate_tax_id_format("US", "00-3920145", "EIN")[0] is False
    assert validate_tax_id_format("IN", "29AABCK4821M1Z5", "GSTIN")[0] is True
    assert validate_tax_id_format("IN", "99AABCK4821M1Z5", "GSTIN")[0] is False
    assert validate_tax_id_format("GB", "GB918273645", "VAT")[0] is True
    assert validate_tax_id_format("DE", "DE123456789", "VAT")[0] is True
    assert validate_tax_id_format("CA", "123456789RC0001", "BN")[0] is True


def test_entity_normalization_and_similarity():
    assert normalize_entity_name("Acme Cloud, Inc.") == "acme cloud"
    assert entity_similarity("Acme Cloud Inc.", "ACME CLOUD INCORPORATED") == 1.0
    assert entity_similarity("Apex Cloud Solutions", "Vanguard Offshore Clearing Ltd") < 0.45
