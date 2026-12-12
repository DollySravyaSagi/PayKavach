FROM python:3.12-slim

WORKDIR /app

# libgomp1 is required by LightGBM on Linux
RUN apt-get update && \
    apt-get install -y --no-install-recommends libgomp1 && \
    rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Pre-generate synthetic UPI dataset, train ML models, and normalize start.sh line endings
RUN python data/generator.py --payments 100000 --seed 42 && \
    python ml/train.py && \
    sed -i 's/\r$//' start.sh && \
    chmod +x start.sh

EXPOSE 8000

CMD ["./start.sh"]
