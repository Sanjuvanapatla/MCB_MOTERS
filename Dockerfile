FROM python:3.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    SHIFTPIN_DATA=/data SHIFTPIN_CONTAINER=1 SHIFTPIN_KEY_FILE=/run/secrets/face_key
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 shiftpin && useradd --uid 10001 --gid 10001 --no-create-home shiftpin \
    && install -d -m 0700 -o shiftpin -g shiftpin /data
COPY deploy/requirements-linux.lock /app/requirements-linux.lock
RUN pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements-linux.lock
COPY shiftpin /app/shiftpin
COPY web-release /app/web-release
COPY models /app/models
COPY manage.py /app/
USER 10001:10001
RUN python -c "from shiftpin.vision import Vision; Vision(1)"
EXPOSE 8765
CMD ["python", "manage.py", "serve", "--mode", "production"]
