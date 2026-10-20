FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir mcp requests
COPY server.py .
EXPOSE 8938
CMD ["python", "server.py"]
