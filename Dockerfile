FROM python:3.12-slim-bookworm AS build
RUN pip install --no-cache-dir uv==0.14.0
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.12-slim-bookworm
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH
RUN useradd --create-home gateway && mkdir /data && chown gateway /data
USER gateway
WORKDIR /data
EXPOSE 8000
ENTRYPOINT ["llm-gateway"]
CMD ["serve", "--host", "0.0.0.0"]
