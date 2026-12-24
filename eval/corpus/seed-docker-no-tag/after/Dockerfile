FROM python:3.13-slim
WORKDIR /app

FROM nginx
COPY --from=0 /app /usr/share/nginx/html
