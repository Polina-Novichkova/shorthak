FROM python:3.11-slim

WORKDIR /app

# Установка зависимостей
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Копирование бота
COPY bot.py .

# Копирование .env (если есть)
COPY .env .env

# Запуск бота
CMD ["python", "bot.py"]