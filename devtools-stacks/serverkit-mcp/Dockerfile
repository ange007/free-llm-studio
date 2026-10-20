FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends openssh-client && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir mcp==2.3.0 requests
COPY server.py .
EXPOSE 8933
CMD ["python", "server.py"]
