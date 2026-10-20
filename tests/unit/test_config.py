import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_defaults_are_safe():
    s = Settings(_env_file=None)
    assert s.app_host == "127.0.0.1"
    assert s.otel_enabled is False
    assert s.reranker_enabled is False
    assert s.allowed_extension_set == {"pdf", "md", "txt", "log"}
    assert s.max_upload_bytes == 20 * 1024 * 1024


def test_overlap_must_be_smaller_than_size():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, chunk_size=200, chunk_overlap=200)


def test_admin_key_not_in_repr():
    s = Settings(_env_file=None, admin_api_key="super-secret")
    assert "super-secret" not in repr(s)


def test_env_override(monkeypatch):
    monkeypatch.setenv("RETRIEVAL_TOP_K", "10")
    assert Settings(_env_file=None).retrieval_top_k == 10
