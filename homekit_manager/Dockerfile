FROM python:3.13-alpine
WORKDIR /app
COPY server.py /app/server.py
COPY additions.py /app/additions.py
COPY web /app/web
COPY icon.png /app/icon.png
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python3", "/app/server.py"]
