FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini pytest.ini ./
COPY app ./app
COPY migrations ./migrations
COPY tests ./tests
COPY tools ./tools

EXPOSE 8000
CMD ["python", "-m", "app.serve"]
