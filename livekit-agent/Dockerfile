FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libportaudio2 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY agent.py deepfilter.py .

# Cache the DeepFilterNet3 ONNX model so the first call does not download it.
RUN python -c "from deepfilter_stream import DeepFilterModel; DeepFilterModel()"
RUN python -c "import voxlock; voxlock.VoxLock(threads=1)"

CMD ["python", "agent.py", "start"]
