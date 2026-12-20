"""External suite prerequisites must reject unexpected downloaded bytes."""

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
