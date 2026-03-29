"""Minimal read-only Streamlit dashboard for EBS-LLM pipeline results.

Entry point: ``ebs-web`` (see pyproject.toml).

Two sections:
- Choropleth map: countries coloured by active KB event count
- Ranked articles table: top articles by final score with events
"""

import sys
from pathlib import Path


def main() -> None:
    """Launch the Streamlit app via CLI."""
    from streamlit.web import cli as stcli

    sys.argv = ["streamlit", "run", str(Path(__file__).with_name("_app.py"))]
    stcli.main()
