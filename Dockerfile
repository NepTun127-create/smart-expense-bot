FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    MPLBACKEND=Agg

# poppler-utils — для pdf2image (растеризація сканованих PDF);
# fonts-dejavu — для коректного відображення кирилиці у matplotlib.
RUN apt-get update && apt-get install -y --no-install-recommends \
        poppler-utils \
        fonts-dejavu \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

CMD ["python", "-m", "src.main"]
