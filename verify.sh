#!/usr/bin/env bash
# N-Editor (NavalDesignSystem) 検証ハーネス (AIエージェント向け)
#
# 使い方:
#   ./verify.sh          高速検証 (構文チェック + tests/unit)
#   ./verify.sh --check  環境確認のみ
#   ./verify.sh --full   重い検証 (tests/ 全体: unit + integration + e2e)
#
# 実行環境の実態:
#   - Poetry管理 (pyproject.toml + poetry.lock)。ただし pytest は本体依存に含まれず、
#     CI (.github/workflows/python-package.yml) は pip install flake8 pytest で別途導入している。
#   - よって実行系は poetry -> .venv/bin/python -> system python3 の順で探索し、
#     pytest が import できた実行系を採用する。
#   - tests/unit は domain/ converters/ infrastructure/ のみ参照でPyQt5非依存。
#     integration / e2e はGUI系依存を含み得るため --full のみ。
set -euo pipefail
cd "$(cd "$(dirname "$0")" && pwd)"

MODE="fast"
case "${1:-}" in
  "")      MODE="fast" ;;
  --check) MODE="check" ;;
  --full)  MODE="full" ;;
  *) echo "使い方: $0 [--check|--full]" >&2; exit 2 ;;
esac

STEP=0
TOTAL=0
step() { STEP=$((STEP + 1)); echo "[${STEP}/${TOTAL}] $1"; }
fail() { echo "VERIFY FAIL"; exit 1; }

# pytest実行系の決定 (poetry -> .venv -> system python3)
PYTEST=""
PYBIN=""
RUNNER_KIND=""
if command -v poetry >/dev/null 2>&1 && poetry run python -c "import pytest" >/dev/null 2>&1; then
  PYTEST="poetry run python -m pytest"
  PYBIN="poetry run python"
  RUNNER_KIND="poetry"
elif [ -x ".venv/bin/python" ] && .venv/bin/python -c "import pytest" >/dev/null 2>&1; then
  PYTEST=".venv/bin/python -m pytest"
  PYBIN=".venv/bin/python"
  RUNNER_KIND=".venv"
elif command -v python3 >/dev/null 2>&1 && python3 -c "import pytest" >/dev/null 2>&1; then
  PYTEST="python3 -m pytest"
  PYBIN="python3"
  RUNNER_KIND="system python3"
fi

# pytestが無くても構文チェックには使えるpythonを確保
if [ -z "$PYBIN" ]; then
  if [ -x ".venv/bin/python" ]; then PYBIN=".venv/bin/python"
  elif command -v python3 >/dev/null 2>&1; then PYBIN="python3"
  fi
fi

if [ "$MODE" = "check" ]; then
  TOTAL=4
  step "poetry の確認"
  if command -v poetry >/dev/null 2>&1; then echo "  poetry: $(poetry --version 2>&1)"; else echo "  poetry: なし (フォールバック: .venv / python3)"; fi

  step "python / venv の確認"
  if [ -d ".venv" ]; then echo "  .venv: あり"; else echo "  .venv: なし"; fi
  if command -v python3 >/dev/null 2>&1; then echo "  python3: $(python3 --version 2>&1)"; else echo "  python3: なし"; fi

  step "pytest実行系の決定結果"
  if [ -n "$PYTEST" ]; then
    echo "  採用: ${RUNNER_KIND} ($PYTEST)"
  else
    echo "  pytestがどの実行系にも無い (CI相当の導入: pip install pytest)"
  fi

  step "テスト資産・フィクスチャの確認"
  if ls tests/unit/test_*.py >/dev/null 2>&1; then
    echo "  tests/unit: $(ls tests/unit/test_*.py | wc -l | tr -d ' ') ファイル"
  else
    echo "  tests/unit: テストが見当たらない"
  fi
  if [ -f "EXAMPLE/naval_oob.txt" ]; then
    echo "  EXAMPLE/naval_oob.txt: あり (gitignore対象のローカルフィクスチャ)"
  else
    echo "  EXAMPLE/naval_oob.txt: なし (依存テストは自動skip)"
  fi
  if [ -n "$PYBIN" ] && $PYBIN -c "import ply" >/dev/null 2>&1; then
    echo "  ply: あり"
  else
    echo "  ply: なし (PLYパーサー系テストは自動skip)"
  fi
  echo "VERIFY PASS"
  exit 0
fi

if [ -z "$PYBIN" ]; then
  TOTAL=1
  step "python実行系の確認"
  echo "  pythonが見つからない"
  fail
fi

compile_step() {
  step "構文チェック (compileall: 主要パッケージ)"
  TARGETS=""
  for d in parser models controllers domain converters infrastructure utils views tests; do
    if [ -d "$d" ]; then TARGETS="$TARGETS $d"; fi
  done
  if [ -f "main.py" ]; then TARGETS="$TARGETS main.py"; fi
  # shellcheck disable=SC2086
  if ! $PYBIN -m compileall -q $TARGETS; then
    echo "  構文エラーあり"
    fail
  fi
}

if [ "$MODE" = "fast" ]; then
  TOTAL=2
  compile_step

  step "ユニットテスト (pytest tests/unit -q)"
  if [ -n "$PYTEST" ]; then
    if ! $PYTEST tests/unit -q; then fail; fi
  else
    # pytest不在時のフォールバック: tests/unit は unittest.TestCase ベースなので
    # 標準の unittest で実行できる (実測: .venv には ply あり pytest なし)。
    # tests/unit に __init__.py が無く discover が使えないため、モジュール名を列挙して渡す
    echo "  pytest不在のため unittest にフォールバック ($PYBIN)"
    MODULES=""
    for t in tests/unit/test_*.py; do
      [ -f "$t" ] || continue
      m=$(echo "$t" | sed -e 's|/|.|g' -e 's|\.py$||')
      MODULES="$MODULES $m"
    done
    if [ -z "$MODULES" ]; then
      echo "  tests/unit にテストが見つからない"
      fail
    fi
    # shellcheck disable=SC2086
    if ! $PYBIN -m unittest $MODULES -q; then fail; fi
  fi
  echo "VERIFY PASS"
  exit 0
fi

# --full
TOTAL=2
compile_step

step "全テスト (pytest tests -q : unit + integration + e2e)"
echo "  注意: integration / e2e はPyQt5等の本体依存を要する場合がある (poetry install 推奨)。"
if [ -z "$PYTEST" ]; then
  echo "  pytestが見つからない"
  fail
fi
if ! $PYTEST tests -q; then fail; fi
echo "VERIFY PASS"
