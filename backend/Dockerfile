
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt requirements.lock.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements.lock.txt \
    && groupadd --system reservix \
    && useradd --system --gid reservix --no-create-home reservix

COPY main.py alembic.ini ./
COPY api/ api/
COPY conversations/ conversations/
COPY core/ core/
COPY integrations/ integrations/
COPY messages/ messages/
COPY models/ models/
COPY repositories/ repositories/
COPY services/ services/
COPY alembic/ alembic/

USER reservix
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
