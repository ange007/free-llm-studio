FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir mcp requests
COPY server.py write_code.py ./
EXPOSE 8939
CMD ["python", "server.py"]
