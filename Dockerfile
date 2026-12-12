FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Pre-generate synthetic UPI dataset and train ML models into the image
RUN python data/generator.py --payments 100000 --seed 42 && \
    python ml/train.py && \
    chmod +x start.sh

EXPOSE 8000

CMD ["./start.sh"]
