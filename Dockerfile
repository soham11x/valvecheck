FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY . .
RUN pip install --no-cache-dir --no-deps -e . && mkdir -p outputs/diagrams outputs/results

ENV PORT=7860
EXPOSE 7860

CMD ["sh", "-c", "valvecheck viewer --diagrams outputs/diagrams --results outputs/results --host 0.0.0.0 --port ${PORT:-7860} --no-open"]
