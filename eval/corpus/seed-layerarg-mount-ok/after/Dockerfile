FROM node:22.11-slim
WORKDIR /app
RUN --mount=type=secret,id=npm,env=NPM_TOKEN npm ci
