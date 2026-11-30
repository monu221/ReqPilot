"""Streamlit Community Cloud setup: install file, secrets template, keyless examples."""

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_requirements_install_this_package():
    lines = [
        line.strip()
        for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    assert lines == ["-e ."]


def test_secrets_template_has_no_key_and_real_secrets_are_ignored():
    data = tomllib.loads((ROOT / ".streamlit" / "secrets.toml.example").read_text("utf-8"))
    assert data == {"GROQ_API_KEY": ""}
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".streamlit/secrets.toml" in ignored and ".env" in ignored


def test_main_file_exists():
    assert (ROOT / "app" / "streamlit_app.py").is_file()
