FROM node:22.11-slim AS build
WORKDIR /app
ARG NPM_TOKEN
RUN npm config set //registry.npmjs.org/:_authToken=$NPM_TOKEN && npm ci
FROM node:22.11-slim
COPY --from=build /app /app
