FROM alpine:3.23
RUN apk add --no-cache python3 py3-aiohttp py3-psycopg libpq ca-certificates tzdata
COPY dashboard.html dashboard.py adapters.py store.py app.py /app/
WORKDIR /app
CMD ["python3","-Bu","app.py"]
