FROM python:3.11-slim

WORKDIR /app

# Устанавливаем зависимости
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Копируем код
COPY Cloud.py .

# Создаём папку для базы данных
RUN mkdir -p /app/data

# Запускаем бота
CMD ["python", "Cloud.py"]