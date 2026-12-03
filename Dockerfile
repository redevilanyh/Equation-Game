FROM python:3.13-slim

WORKDIR /app
COPY equation_engine.py server.py ./
COPY static ./static

ENV PYTHONUNBUFFERED=1
EXPOSE 8080

CMD ["python3", "server.py"]
