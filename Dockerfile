FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN groupadd --system stars && useradd --system --gid stars --home-dir /app stars

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY main.py .
COPY bot ./bot

RUN mkdir -p /app/data && chown -R stars:stars /app

USER stars

CMD ["python", "main.py"]
