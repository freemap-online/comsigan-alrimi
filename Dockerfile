FROM mcr.microsoft.com/playwright/python:v1.66.0-noble

WORKDIR /app
COPY . .

RUN pip install --no-cache-dir -r requirements.txt

CMD gunicorn --bind 0.0.0.0:${PORT:-5000} --workers 1 --threads 4 --timeout 120 comcigan_app:app
