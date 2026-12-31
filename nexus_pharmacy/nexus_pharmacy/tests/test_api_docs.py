"""The Swagger page must describe the calls as they are now. If this fails: python api-docs/build.py"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

DOCS = Path(__file__).parents[3] / "api-docs"


@pytest.mark.skipif(not DOCS.exists(), reason="only the app folder is here")
def test_the_api_description_is_up_to_date():
    # In its own process, so that loading the modules doesn't touch the other tests.
    code = f"import sys,json;sys.path.insert(0,{str(DOCS)!r});import build;print(json.dumps(build.back_office()))"
    made = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, check=True)
    saved = [json.loads((DOCS / f"{name}.json").read_text(encoding="utf-8")) for name in ("office", "public")]
    assert json.loads(made.stdout) == saved
