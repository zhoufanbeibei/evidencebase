FROM python:3.11-slim

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src

RUN python -m pip install --no-cache-dir .

COPY data ./data
COPY experiments ./experiments

ENV PYTHONUNBUFFERED=1

EXPOSE 8001 8502

CMD ["uvicorn", "evidencebase.api:app", "--host", "0.0.0.0", "--port", "8001"]
