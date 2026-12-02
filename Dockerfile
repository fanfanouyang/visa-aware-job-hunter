FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# A safe, offline end-to-end demo. Supply your own configuration for live runs.
CMD ["python", "run.py", "--mock"]
