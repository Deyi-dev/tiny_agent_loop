FROM nikolaik/python-nodejs:python3.12-nodejs22-slim

WORKDIR /app

# Install Python deps via uv (lockfile already exists)
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

# Copy project
COPY . .


# Agent needs a terminal for interactive REPL
CMD ["uv", "run", "python3", "agent.py"]
