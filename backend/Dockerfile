FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
# These keys are only used to start Django for this one command.
RUN DJANGO_SECRET_KEY=build WEBHOOK_SIGNING_KEY=build EMAIL_HOST=build PHOTOS_BUCKET=build SECRETS_KEYS=build \
    python manage.py collectstatic --noinput

RUN useradd --create-home --uid 1000 app
USER app

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 CMD \
    ["python", "-c", "from urllib.request import urlopen; urlopen('http://localhost:8000/api/v1/health/live/', timeout=4)"]
CMD ["gunicorn", "-c", "config/gunicorn.py", "config.wsgi"]
