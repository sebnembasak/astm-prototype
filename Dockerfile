FROM python:3.12-slim AS build

# Without a compiler, sgp4 silently falls back to its much slower pure-Python version.
RUN apt-get update && apt-get install -y --no-install-recommends g++

COPY requirements.txt .
RUN python -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt


FROM python:3.12-slim

LABEL org.opencontainers.image.source=https://github.com/sebnembasak/astm-prototype

ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN useradd --create-home --uid 1000 astm
WORKDIR /app
RUN install --directory --owner=astm data

COPY --from=build /opt/venv /opt/venv

USER astm
# Fetch Earth orientation data now; otherwise the first analysis in every new container waits for it.
RUN python -c "from astropy.time import Time; Time.now().ut1"

COPY . .
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
