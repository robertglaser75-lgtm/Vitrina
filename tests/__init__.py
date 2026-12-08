"""Tests package with isolated AppData/config paths so tests never overwrite user settings."""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile


def _isolate_test_appdata() -> None:
    if os.environ.get("VITRINA_TEST_APPDATA_ISOLATED") == "1":
        return
    test_appdata = tempfile.mkdtemp(prefix="vitrina_test_appdata_")
    os.environ["LOCALAPPDATA"] = test_appdata
    os.environ["APPDATA"] = test_appdata
    os.environ["XDG_CONFIG_HOME"] = test_appdata
    os.environ["VITRINA_TEST_APPDATA_ISOLATED"] = "1"
    atexit.register(lambda: shutil.rmtree(test_appdata, ignore_errors=True))


_isolate_test_appdata()
