FROM python:3.12-slim
RUN pip install --no-cache-dir fastapi uvicorn httpx prometheus-client "psycopg[binary]"
ARG VERSION=v1
ENV VERSION=$VERSION
COPY app.py /app/app.py
WORKDIR /app
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
