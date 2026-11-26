FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
        openjdk-21-jre-headless \
        git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY pipeline.sh ./
RUN sed -i 's/\r$//' pipeline.sh && chmod +x pipeline.sh

ENTRYPOINT ["./pipeline.sh"]