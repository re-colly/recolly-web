from __future__ import annotations

from pathlib import Path

from app.services.redaction import redact_secrets, shannon_entropy

FIXTURE = Path(__file__).parent / "fixtures" / "secrets.txt"


def test_fixture_secrets_are_redacted_without_values():
    raw = FIXTURE.read_text()
    result = redact_secrets(raw)
    assert "ghp_" not in result.text
    assert "AIza" not in result.text
    assert "AKIA" not in result.text
    assert "sk-" not in result.text
    assert "Bearer " not in result.text
    assert "Xq7vN2pL9rT4wY8zA1bC3dE6" not in result.text
    assert "BEGIN PRIVATE KEY" not in result.text
    assert set(result.hits) >= {
        "github_token",
        "google_api_key",
        "aws_access_key",
        "openai_key",
        "bearer_token",
        "private_key",
        "generic_high_entropy",
    }
    for hit in result.hits:
        assert "ghp_" not in hit
        assert "AIza" not in hit


def test_normal_text_is_not_redacted():
    result = redact_secrets("Let us review the deployment checklist tomorrow.")
    assert result.hits == []
    assert result.text == "Let us review the deployment checklist tomorrow."


def test_entropy_threshold():
    assert shannon_entropy("aaaaaaaaaaaaaaaaaaaaaaaa") == 0.0
    assert shannon_entropy("Xq7vN2pL9rT4wY8zA1bC3dE6") >= 4.0
