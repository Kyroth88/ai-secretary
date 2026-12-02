# Start from an official, lightweight Python base image
FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py config.py ./
COPY services ./services

CMD ["python", "-u", "main.py"]
