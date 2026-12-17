FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir uv==0.8.3
COPY pyproject.toml uv.lock ./
COPY study_journal/ ./study_journal/
RUN uv sync --frozen --no-dev
ENV PATH="/app/.venv/bin:$PATH"
CMD ["study-journal", "run"]
