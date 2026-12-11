FROM python:3.11-slim
WORKDIR /app
COPY src ./src
COPY examples ./examples
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1
RUN mkdir /data
CMD ["python", "-m", "replayloom", "--db", "/data/replay.sqlite", "serve", "--host", "0.0.0.0"]
