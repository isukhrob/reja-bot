FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=UTC

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Railway/Fly'da volume ulasangiz shu joyga ulang
ENV DB_PATH=/data/reja.db
VOLUME ["/data"]

CMD ["python", "main.py"]
