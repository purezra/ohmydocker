FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
COPY data/ ./data/

EXPOSE 7860

ENV METATUBE_BASE="https://metahub1-metatube1.hf.space"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860"]
