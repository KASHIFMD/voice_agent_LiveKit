FROM python:3.11-slim

WORKDIR /app

ENV STREAMLIT_BROWSER_GATHER_USAGE_STATS=false \
    BACKEND_URL=http://backend:8000

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .

EXPOSE 3001

CMD ["streamlit", "run", "app.py", "--server.port", "3001", "--server.address", "0.0.0.0", "--server.headless", "true"]
