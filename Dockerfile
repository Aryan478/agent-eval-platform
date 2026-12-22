# Stage 1: build the React frontend
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
# vite.config.ts writes to ../agenteval/static, so give it a parent directory
RUN mkdir -p /agenteval && npm run build

# Stage 2: Python server (standard library only, no pip packages needed)
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY agenteval/ agenteval/
COPY extra_tasks/ extra_tasks/
COPY baselines/ baselines/
COPY data/ data/
COPY --from=web /agenteval/static agenteval/static
RUN useradd --create-home --uid 10001 app && chown -R app /app
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz')" || exit 1
# Read-only on purpose: the Run screen executes submitted code and must not be public.
CMD ["python", "-m", "agenteval", "--db", "data/demo.db", "--tasks-dir", "extra_tasks", "serve", "--host", "0.0.0.0", "--port", "8000", "--read-only"]
