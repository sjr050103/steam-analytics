import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "verify_env.py"


def run_verify(*args):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )


def test_real_env_all_pass():
    result = run_verify()
    assert result.returncode == 0, result.stdout + result.stderr
    out = result.stdout
    assert "[PASS] db.games: 行数 5000" in out
    assert "[PASS] db.reviews: 行数 50000" in out
    assert "[PASS] model.model_positive_rate.joblib: 可加载，特征 76 维" in out
    assert "[PASS] model.model_pre_release.joblib: 可加载，特征 90 维" in out
    assert "[PASS] api.routes: /api 路由 19 条（routes=19）" in out
    assert "[done] pass=" in out
    assert "fail=0" in out


def test_strict_real_env_returns_zero():
    result = run_verify("--strict")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "fail=0" in result.stdout
    assert "warn=0" in result.stdout


def test_missing_db_fails_with_exit_code_one(tmp_path):
    result = run_verify("--db", str(tmp_path / "nope.db"), "--skip-api")
    assert result.returncode == 1
    assert "[FAIL] database:" in result.stdout
    assert "fail=1" in result.stdout


def test_empty_processed_dir_fails(tmp_path):
    result = run_verify("--processed", str(tmp_path), "--skip-api")
    assert result.returncode == 1
    assert "[FAIL] artifacts.json:" in result.stdout
    assert "[FAIL] model.model_positive_rate.joblib:" in result.stdout
