# The online demo: sample invoices and saved answers only. It needs no API keys.
#   docker build -t gst-document-checker .
#   docker run --rm -p 8010:8010 gst-document-checker

FROM node:24-slim AS screens
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY gstcheck/ gstcheck/
COPY backend/ backend/
COPY reference/ reference/
COPY samples/ samples/
COPY --from=screens /frontend/dist frontend/dist
RUN useradd --create-home demo
USER demo
ENV DEMO_MODE=on PORT=8010 PYTHONUNBUFFERED=1
EXPOSE 8010
# One process, because each visitor's demo belongs to the process that started it.
CMD ["sh", "-c", "exec python -m uvicorn --factory backend.main:create_app --host 0.0.0.0 --port $PORT"]
