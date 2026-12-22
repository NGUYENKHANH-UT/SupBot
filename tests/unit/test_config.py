import pytest

from config import ConfigError, load_settings


def test_defaults_work_for_dry_run():
    s = load_settings({}, require_openai=False)
    assert s.chunking == "auto"
    assert s.image_mode == "strip"
    assert (s.chunk_size, s.chunk_overlap) == (800, 400)


def test_requires_openai_key_outside_dry_run():
    with pytest.raises(ConfigError, match="OPENAI_API_KEY"):
        load_settings({}, require_openai=True)


def test_rejects_unknown_chunking():
    with pytest.raises(ConfigError, match="CHUNKING"):
        load_settings({"CHUNKING": "foo"}, require_openai=False)


def test_rejects_unknown_image_mode():
    with pytest.raises(ConfigError, match="IMAGE_MODE"):
        load_settings({"IMAGE_MODE": "ocr"}, require_openai=False)


def test_rejects_non_https_zendesk_url():
    with pytest.raises(ConfigError, match="https"):
        load_settings({"ZENDESK_BASE_URL": "http://x.test"}, require_openai=False)


def test_fingerprint_changes_with_chunking():
    a = load_settings({"CHUNKING": "small"}, require_openai=False)
    b = load_settings({"CHUNKING": "large"}, require_openai=False)
    assert a.config_fingerprint() != b.config_fingerprint()


def test_fingerprint_changes_with_image_mode():
    a = load_settings({"IMAGE_MODE": "strip"}, require_openai=False)
    b = load_settings({"IMAGE_MODE": "vlm_caption"}, require_openai=False)
    assert a.config_fingerprint() != b.config_fingerprint()