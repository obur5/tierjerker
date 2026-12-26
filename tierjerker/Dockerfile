FROM alpine:3.23
RUN apk add --no-cache python3 py3-aiohttp tzdata
COPY store.py app.py /app/
WORKDIR /app
CMD ["python3","-Bu","app.py"]
