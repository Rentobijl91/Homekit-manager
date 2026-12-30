FROM ghcr.io/home-assistant/base:3.24
RUN apk add --no-cache python3
WORKDIR /app
COPY server.py /app/server.py
COPY web /app/web
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python3", "/app/server.py"]
