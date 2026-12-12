FROM ubuntu:24.04

ENV PATH="/opt/venv/bin:${PATH}" \
    PLAYWRIGHT_BROWSERS_PATH=/opt/playwright \
    PYTHONUNBUFFERED=1

COPY requirements.txt /tmp/requirements.txt
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates libatomic1 python3-venv tzdata \
    && python3 -m venv /opt/venv \
    && pip install --no-cache-dir -r /tmp/requirements.txt \
    && python -m playwright install --with-deps chromium \
    && chmod -R a+rX /opt/playwright \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 monitor \
    && install -d -m 0700 -o monitor -g monitor /var/lib/movie-monitor

WORKDIR /app
COPY . .
USER monitor
CMD ["python", "main.py"]
