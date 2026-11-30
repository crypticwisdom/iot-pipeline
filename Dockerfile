FROM python:3.13-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY pipeline ./pipeline
COPY tests ./tests

# Outputs land in /app/out — mount a host folder there to keep them.
CMD ["python", "-m", "pipeline", "run", "--data-dir", "./pipeline/data", "--out-dir", "./out"]
