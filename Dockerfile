FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

RUN useradd --create-home --uid 10001 appuser

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY server ./server
COPY tools ./tools
COPY database ./database
COPY data ./data

RUN python -m database.seed \
    && chown -R appuser:appuser /app

USER appuser

CMD ["python", "-m", "app.main"]
