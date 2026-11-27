#!/usr/bin/env bash
# 작사 코치 실행 스크립트. 프로젝트 루트(이 파일이 있는 폴더)에서 실행한다.
#   ./run.sh api     → POST /query API (http://localhost:8000, 문서: /docs)
#   ./run.sh app     → Streamlit 화면 (http://localhost:8501)
#   ./run.sh test    → 자동 테스트(실제 LLM 호출 없음)
#   ./run.sh eval N  → N차 자체 평가(실제 Bedrock 호출, 비용 발생) → evaluation/roundN_report.md
# AWS 키는 .env(AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_DEFAULT_REGION=us-east-1)에 둔다. 커밋하지 않는다.
set -euo pipefail
cd "$(dirname "$0")"

case "${1:-api}" in
  api)  exec uvicorn api:app --app-dir src --host 0.0.0.0 --port "${PORT:-8000}" ;;
  app)  exec streamlit run src/app.py --server.port "${PORT:-8501}" ;;
  test) exec python -m pytest tests -q ;;
  eval)
    n="${2:?라운드 번호를 주세요: ./run.sh eval 1}"
    extra=()
    if [ "$n" -gt 1 ]; then extra=(--compare "evaluation/round$((n - 1))_results.json"); fi
    exec python evaluation/run_eval.py --round "$n" --label "${LABEL:-round $n}" "${extra[@]}" ;;
  *) echo "사용법: ./run.sh [api|app|test|eval N]"; exit 1 ;;
esac
