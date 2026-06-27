from app.core.logging import scrub


def test_scrub_removes_email():
    assert "[EMAIL]" in scrub("contact john.doe@example.com now")


def test_scrub_masks_long_account_numbers():
    out = scrub("acct 1234567890123456 balance")
    assert "1234567890123456" not in out


def test_scrub_masks_iban():
    out = scrub("GB82WEST12345698765432 is the iban")
    assert "GB82WEST12345698765432" not in out
