FROM python:3.11-slim AS build
WORKDIR /build
COPY requirements.txt requirements-dev.txt ./
ARG DEPS=requirements.txt
RUN pip install --no-cache-dir --prefix=/install -r "$DEPS"

FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 cinema
COPY --from=build /install /usr/local
RUN python -m pip install --no-cache-dir --upgrade pip wheel "setuptools>=84.1.0"
WORKDIR /app
COPY --chown=cinema:cinema . .
RUN mkdir -p /app/models && chown cinema:cinema /app/models
USER cinema
CMD ["uvicorn","main:app","--host","0.0.0.0","--port","8000","--no-access-log"]
