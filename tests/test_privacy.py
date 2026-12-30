from __future__ import annotations

import tempfile
import tomllib
from pathlib import Path

import pytest

import app

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def temp_root(tmp_path, monkeypatch):
    """Send temp files to an empty directory and bypass cached parses."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    app._parse_statement.clear()
    return tmp_path


def test_statement_copy_is_deleted_after_parsing(temp_root, monkeypatch):
    sample = ROOT / "kharchalens" / "sample_data" / "sample_statement_hdfc.xlsx"
    seen = []
    parse_file = app._parse_file

    def _spy(temp_file, *args):
        seen.append(Path(temp_file))
        assert Path(temp_file).exists()
        return parse_file(temp_file, *args)

    monkeypatch.setattr(app, "_parse_file", _spy)

    transactions, _ = app._parse_statement(sample.read_bytes(), ".xlsx", None, "")

    assert transactions
    assert seen[0].is_relative_to(temp_root)
    assert list(temp_root.iterdir()) == []


@pytest.mark.parametrize(
    "file_bytes, suffix, password, error",
    [
        (b"not a workbook", ".xlsx", None, ValueError),
        (
            (ROOT / "tests" / "fixtures" / "hdfc_sample_encrypted.pdf").read_bytes(),
            ".pdf",
            "wrong",
            app.PdfIncorrectPassword,
        ),
    ],
)
def test_statement_copy_is_deleted_when_parsing_fails(
        temp_root, file_bytes, suffix, password, error,
):
    with pytest.raises(error):
        app._parse_statement(file_bytes, suffix, password, "")

    assert list(temp_root.iterdir()) == []


def test_streamlit_config_keeps_the_app_private():
    config = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))

    assert config["browser"]["gatherUsageStats"] is False
    assert config["server"]["address"] == "localhost"
