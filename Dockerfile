# Образ сервера «Прокат автомобилей» (ЛР5)
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Europe/Minsk

WORKDIR /app

# Сначала зависимости — этот слой кешируется и не пересобирается при правке кода
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Код сервера, SQL-скрипты базы и скрипты запуска
COPY app ./app
COPY db ./db
COPY scripts ./scripts

EXPOSE 8000

CMD ["python", "scripts/start.py"]
