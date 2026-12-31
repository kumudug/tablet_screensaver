FROM python:3.14-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY app/requirements.txt .
RUN pip install -r requirements.txt

COPY app/screensaver ./screensaver

# Runs as an unprivileged user. Only /data is written to.
RUN useradd --system --uid 10001 --home-dir /nonexistent --shell /usr/sbin/nologin screensaver \
 && mkdir /data && chown screensaver /data
USER 10001
VOLUME ["/data"]
EXPOSE 8080

HEALTHCHECK --interval=60s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=4).status == 200 else 1)"

CMD ["python", "-m", "screensaver"]
