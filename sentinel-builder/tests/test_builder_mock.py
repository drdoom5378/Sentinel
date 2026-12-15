"""Mock-backend test of the Sentinel Builder loop (no GPU, no model download)."""
import json, os, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sentinel_builder import MockBackend, build, parse_plan

F = chr(96) * 3
def block(s):
    return F + "python\n" + s + "\n" + F

PLAN = json.dumps({"files": [
    {"path": "requirements.txt", "purpose": "dependencies"},
    {"path": "app/__init__.py", "purpose": "package marker"},
    {"path": "app/main.py", "purpose": "FastAPI app with SQLite and a health route"},
    {"path": "tests/test_main.py", "purpose": "pytest tests"},
]})
MAIN_BUGGY = "from fastapi import FastAPI\n\napp = FastAPI()\n\n@app.get('/health')\ndef health():\n    return {'status': 'ok' \n"
MAIN_FIXED = "from fastapi import FastAPI\n\napp = FastAPI()\n\n\n@app.get('/health')\ndef health():\n    return {'status': 'ok'}\n"
TEST = "from fastapi.testclient import TestClient\nfrom app.main import app\n\ndef test_health():\n    r = TestClient(app).get('/health')\n    assert r.status_code == 200\n    assert r.json() == {'status': 'ok'}\n"

def test_parse_plan_rejects_parent_paths():
    plan = parse_plan('{"files": ["a.py", "../evil.py", {"path": "b/c.py", "purpose": "x"}]}')
    assert [p["path"] for p in plan] == ["a.py", "b/c.py"]

def test_loop_fixes_syntax_error(tmp_path):
    out = str(tmp_path / "proj")
    script = [PLAN, "fastapi\nhttpx\npytest\n", "", block(MAIN_BUGGY), block(TEST),
              block(MAIN_FIXED), block(TEST), "", block(MAIN_FIXED), block(TEST)]
    mock = MockBackend(script)
    ok = build("A tiny health-check API", out, mock, rounds=3, log=lambda *a: None)
    report = json.load(open(os.path.join(out, "sentinel_build_report.json")))
    assert report["history"][0]["ok"] is False, "first check should fail on the syntax error"
    assert ok is True and report["passed"] is True
    assert "return {'status': 'ok'}" in open(os.path.join(out, "app/main.py")).read()
    assert any("Checks failed" in c for c in mock.calls), "errors must be fed back to the model"

def test_loop_stops_after_n_rounds(tmp_path):
    out = str(tmp_path / "proj2")
    script = [PLAN, "", "", block(MAIN_BUGGY), block(TEST)] + [block(MAIN_BUGGY), "", block(TEST)] * 6
    mock = MockBackend(script)
    ok = build("still broken", out, mock, rounds=2, log=lambda *a: None)
    assert ok is False
    report = json.load(open(os.path.join(out, "sentinel_build_report.json")))
    assert report["passed"] is False
