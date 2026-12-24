FROM golang:1.25-alpine AS build
RUN go build -o /bin/app ./...

FROM build AS check
RUN go vet ./...

FROM scratch
COPY --from=build /bin/app /app
