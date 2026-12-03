FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir uv==0.8.3
COPY pyproject.toml uv.lock ./
COPY journal.py bot.py reflections.py cli.py ./
RUN uv sync --frozen --no-dev
ENV PATH="/app/.venv/bin:$PATH"
CMD ["study-journal", "run"]
