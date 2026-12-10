FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    GAME_HOST=0.0.0.0 \
    GAME_PORT=8081 \
    GAME_WORLD=mapa1 \
    GAME_MAX_PLAYERS=20 \
    REDIS_HOST=cimsi-redis_redis \
    REDIS_PORT=6379 \
    TOKEN_MANAGER_URL=ws://cimsi-token_token-manager:8765

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ ./

EXPOSE 8081
CMD ["python", "server.py"]
