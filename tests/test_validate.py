import os
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VALIDATE = ROOT / "scripts" / "validate.py"
SCHEMA = ROOT / "scripts" / "schema.sql"


def run_validate(*args):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    return subprocess.run(
        [sys.executable, str(VALIDATE), *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )


def test_real_db_no_warnings():
    result = run_validate()
    assert result.returncode == 0, result.stdout + result.stderr
    out = result.stdout
    assert "[info] games=5000" in out
    assert "[done] warnings=0" in out
    for keyword in ("metacritic", "topics", "voted_up", "review_text", "achievements", "release_year"):
        assert keyword in out, f"输出缺少检查项关键字: {keyword}"


def test_strict_real_db_returns_zero():
    result = run_validate("--strict")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "[done] warnings=0" in result.stdout


def test_strict_reports_bad_data_with_exit_code_one(tmp_path):
    db_path = tmp_path / "bad.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    conn.execute(
        """INSERT INTO games (
            appid, name, positive, negative, positive_rate, owners_mid, price,
            release_year, metacritic, achievements, windows, mac, linux,
            languages_count, required_age
        ) VALUES (999999, 'Bad Game', 10, 10, 0.5, 1000, 9.99,
                  2020, 150, 0, 1, 1, 0, 5, 0)"""
    )
    conn.commit()
    conn.close()

    strict = run_validate("--strict", "--db", str(db_path))
    assert strict.returncode == 1
    assert "[WARN]" in strict.stdout
    assert "metacritic" in strict.stdout
    assert "[done] warnings=1" in strict.stdout

    default = run_validate("--db", str(db_path))
    assert default.returncode == 0
    assert "[done] warnings=1" in default.stdout
