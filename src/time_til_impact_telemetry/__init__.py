"""Time 'Til Impact's link to the Star Citizen Game Telemetry service (game 5.0+). Read-only.

The generated stubs in `sc/` and the files in `proto/` come from CIG's Star Citizen SDK and are
under CIG's licence (LicenseRef-StarCitizen-Developer-Terms.txt, beside this file); see NOTICE.md.
They are copied unchanged. This package is the only place that imports them, the only place that
reads the game's passphrase, and it never asks the game to do anything.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def add_stub_path():
    """The generated stubs import `sc.game.telemetry.v1` as a top-level package; it lives here."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
