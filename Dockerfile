FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8080

ARG SURUM=v1
ENV SURUM=${SURUM}

WORKDIR /uygulama

RUN useradd -u 10001 -m kullanici && mkdir -p /uygulama/veri && chown -R kullanici:kullanici /uygulama

COPY --chown=kullanici:kullanici uygulama.py /uygulama/uygulama.py
COPY --chown=kullanici:kullanici sayfa.html /uygulama/sayfa.html

USER 10001

EXPOSE 8080

CMD ["python", "uygulama.py"]
