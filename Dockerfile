# python 3.15.2-alpine3.24 multi-arch index (amd64 and arm64 release builds)
FROM python:3.15.3-alpine3.24@sha256:8dd93c7c85ffa0a934cdbc771f47a0ed90866abb0a0a06ecc3a158764db1d9f1

RUN apk add --no-cache \
    build-base \
    libffi-dev \
    openssl-dev

RUN pip install poetry

WORKDIR /action

COPY pyproject.toml poetry.lock ./

RUN poetry config virtualenvs.create true
RUN poetry config virtualenvs.in-project true

COPY . .

RUN poetry install --no-root --without dev

ENV PYTHONPATH=/action/src
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh
ENTRYPOINT ["/entrypoint.sh"]
