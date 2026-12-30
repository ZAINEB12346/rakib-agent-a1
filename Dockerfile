# syntax=docker/dockerfile:1
# RAKIB - Agent A1. À construire depuis ce dossier, dans le paquet assemblé (il contient donnees/) :
#   docker build -t rakib-a1:1.0.0 .            image de service
#   docker build --target test -t rakib-a1:test .   puis : docker run --rm rakib-a1:test
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 a1
WORKDIR /app
COPY requirements.txt requirements-dev.txt ./
# Derrière un proxy TLS (facultatif) : --build-arg https_proxy=... --secret id=ca_proxy,src=<ca.crt>
RUN --mount=type=secret,id=ca_proxy,required=false \
    if [ -f /run/secrets/ca_proxy ]; then export PIP_CERT=/run/secrets/ca_proxy; fi; \
    pip install --no-cache-dir -r requirements.txt
COPY a1/ a1/
COPY config/ config/
COPY donnees/ donnees/
COPY exemples/ exemples/

FROM base AS test
RUN --mount=type=secret,id=ca_proxy,required=false \
    if [ -f /run/secrets/ca_proxy ]; then export PIP_CERT=/run/secrets/ca_proxy; fi; \
    pip install --no-cache-dir -r requirements-dev.txt
COPY tests/ tests/
USER a1
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/"]

FROM base AS service
USER a1
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=30s CMD python -c "import os,ssl,urllib.request as u;t=bool(os.environ.get('A1_TLS_CERTIFICAT'));u.urlopen(('https' if t else 'http')+'://127.0.0.1:8080/ready',context=ssl._create_unverified_context() if t else None)"
ENTRYPOINT ["python", "-m", "a1"]
CMD ["servir"]
