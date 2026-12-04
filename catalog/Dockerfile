FROM python:3.12-slim
WORKDIR /app
COPY catalog/*.py ./catalog/
COPY catalog/data/catalog.json ./catalog/data/catalog.json
COPY catalog/data/equipment.json ./catalog/data/equipment.json
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python", "catalog/refresh_offers.py"]
