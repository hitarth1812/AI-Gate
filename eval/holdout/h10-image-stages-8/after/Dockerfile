# syntax=docker/dockerfile:1.7
FROM node:22.9.0-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN --mount=type=secret,id=npmrc,target=/root/.npmrc npm ci
COPY . .
RUN npm run build

FROM build AS test
RUN npm test

FROM nginx:1.27.2-alpine
COPY --from=build /app/dist /usr/share/nginx/html
