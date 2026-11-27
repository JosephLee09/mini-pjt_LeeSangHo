# 작사 코치 — 클린 환경 재현용 이미지 (선택 산출물)
# 빌드:  docker build -t lyric-coach .
# 실행:  docker run --rm -p 8000:8000 --env-file .env lyric-coach          (API)
#        docker run --rm -p 8501:8501 --env-file .env lyric-coach app      (화면)
# AWS 키는 이미지에 넣지 않고 실행할 때 --env-file로만 넘긴다.
FROM python:3.13-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src ./src
COPY data ./data
COPY evaluation ./evaluation
COPY tests ./tests
COPY .streamlit ./.streamlit
COPY run.sh .
RUN chmod +x run.sh

EXPOSE 8000 8501
ENTRYPOINT ["./run.sh"]
CMD ["api"]
