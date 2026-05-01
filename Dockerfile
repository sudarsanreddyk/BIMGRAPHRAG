FROM python:3.12-slim

WORKDIR /app

# System deps for building wheels
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential curl && \
    rm -rf /var/lib/apt/lists/*

# Install Python deps (no GPU torch needed — app only calls llama.cpp API)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code (main UI: streamlitapp.py)
COPY *.py ./
COPY cypher/ cypher/
COPY data/ data/
COPY kg_schema.json ./

EXPOSE 8501

CMD ["streamlit", "run", "streamlitapp.py", "--server.port", "8501", "--server.address", "0.0.0.0"]
