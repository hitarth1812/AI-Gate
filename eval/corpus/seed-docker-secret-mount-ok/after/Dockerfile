FROM python:3.13-slim
WORKDIR /app
ARG API_TOKEN
ENV TOKEN_URL=https://auth.example.com/token
COPY .env.example /app/.env.example
RUN --mount=type=secret,id=npm cp /run/secrets/npm /root/.npmrc && npm ci && rm /root/.npmrc
