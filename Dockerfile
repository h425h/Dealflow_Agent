# Works on Bedrock AgentCore Runtime (build with --platform linux/arm64), App Runner and ECS.
FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY tieout ./tieout
RUN pip install --no-cache-dir ".[agent,server]" && useradd --no-create-home app
USER app
EXPOSE 8080
CMD ["uvicorn", "tieout.api:app", "--host", "0.0.0.0", "--port", "8080"]
