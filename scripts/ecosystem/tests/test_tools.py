"""External suite prerequisites must reject unexpected downloaded bytes."""

import hashlib
import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import install_ecosystem_tools as tools


def test_decoder_checksum_failure_prevents_extraction_and_build(tmp_path, monkeypatch):
    monkeypatch.setattr(
        tools.urllib.request, "urlopen", lambda *args, **kwargs: io.BytesIO(b"changed")
    )
    output = tmp_path / "tools"
    with pytest.raises(ValueError, match="checksum mismatch"):
        tools.install(output)
    assert list(output.iterdir()) == []
    with pytest.raises(FileExistsError):
        tools.install(output)


def test_engine_identifies_installer_and_still_verifies_archive(tmp_path, monkeypatch):
    calls = []

    def download(request, *, timeout):
        calls.append((request.full_url, request.get_header("User-agent"), timeout))
        return io.BytesIO(b"unexpected archive")

    monkeypatch.setattr(tools.urllib.request, "urlopen", download)
    spec = {
        "name": "language-tool",
        "url": "https://languagetool.org/download/LanguageTool-6.6.zip",
        "archive_sha256": hashlib.sha256(b"expected").hexdigest(),
    }
    with pytest.raises(ValueError, match="archive checksum mismatch"):
        tools.install_engine(spec, tmp_path, None)
    assert calls == [(spec["url"], tools.USER_AGENT, 120)]
    assert not (tmp_path / "language-tool").exists()
