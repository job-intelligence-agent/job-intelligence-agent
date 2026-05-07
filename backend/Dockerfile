FROM python:3.11-slim-bookworm

WORKDIR /app

# Pinned to bookworm (Debian 12) intentionally — `python:3.11-slim` now points
# to trixie (Debian 13), where Playwright's `install --with-deps` step fails
# because two of the fallback Ubuntu 20.04 font packages no longer exist
# (ttf-ubuntu-font-family, ttf-unifont). Bookworm has them.

# Install Playwright's Chromium runtime deps explicitly. This list is the
# Debian-equivalent set of what `playwright install --with-deps` would pull
# on Ubuntu — install via apt directly so we never depend on Playwright's
# OS-detection logic, which breaks on each new Debian release.
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    fonts-liberation \
    libasound2 \
    libatk-bridge2.0-0 \
    libatk1.0-0 \
    libatspi2.0-0 \
    libcairo2 \
    libcups2 \
    libdbus-1-3 \
    libdrm2 \
    libgbm1 \
    libglib2.0-0 \
    libnspr4 \
    libnss3 \
    libpango-1.0-0 \
    libx11-6 \
    libxcb1 \
    libxcomposite1 \
    libxdamage1 \
    libxext6 \
    libxfixes3 \
    libxkbcommon0 \
    libxrandr2 \
    xvfb \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Browser binaries only — system deps already installed above.
RUN playwright install chromium

RUN python -m spacy download en_core_web_sm

COPY . .

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
