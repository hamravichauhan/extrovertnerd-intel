FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=7860

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libxml2-dev \
    libxslt1-dev \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m -u 1000 user

COPY --chown=user:user requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY --chown=user:user . /app

RUN mkdir -p /app/data /app/downloads /app/static/cards /app/static/audio /app/instagram_posts \
    && chown -R user:user /app

USER user

EXPOSE 7860

CMD ["python", "run_production.py"]
