# Official Playwright image: includes Python, Chromium and all the system libraries it needs.
# The version must match playwright in requirements.txt.
FROM mcr.microsoft.com/playwright/python:v1.66.0-noble

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py .

# Run as the image's normal (non-root) user, which is safer when visiting unknown websites
USER pwuser

# Render sets PORT; default to 8000 when running the container locally
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
