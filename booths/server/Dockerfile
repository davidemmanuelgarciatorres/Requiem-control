# Opcional. El puerto se publica solo en este equipo; ver docs/INSTALACION.md antes de abrirlo a la red.
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-spa && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml ./
COPY booths ./booths
RUN pip install --no-cache-dir . && useradd --create-home --uid 1000 booths && mkdir /data && chown booths /data
USER booths
ENV BOOTHS_DATA_DIR=/data BOOTHS_HOST=0.0.0.0
VOLUME /data
EXPOSE 8765
CMD ["booths", "serve"]
