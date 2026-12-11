FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY summarizer.py app.py config.py history.py ./
RUN mkdir -p /data

EXPOSE 3002
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "3002"]
