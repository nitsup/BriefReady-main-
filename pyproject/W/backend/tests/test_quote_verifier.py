"""Quote verification tests."""

from app.services.quote_verifier import verify_quote


def test_quote_verifier_normalizes_spacing_punctuation_and_returns_span():
    source = "Build a  modern website, please."

    result = verify_quote(source, "modern,   website")

    assert result.verified is True
    assert source[result.start_index:result.end_index] == "modern website"


def test_quote_verifier_rejects_nonexistent_quote():
    result = verify_quote("Build a website.", "Build a mobile app")

    assert result.verified is False
    assert result.start_index is None
    assert result.end_index is None
