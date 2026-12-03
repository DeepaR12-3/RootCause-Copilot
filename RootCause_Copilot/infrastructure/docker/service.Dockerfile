# One image definition for all sample services. Build with:
#   docker build -f infrastructure/docker/service.Dockerfile --build-arg SERVICE=payment -t rootcause/payment:1.0 .
FROM python:3.12-slim
ARG SERVICE=storefront
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 SERVICE=${SERVICE}
WORKDIR /app
COPY sample-services/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY sample-services/shop_common.py sample-services/db.py sample-services/traffic.py ./
COPY sample-services/${SERVICE}/ ./${SERVICE}/
RUN useradd --uid 1000 --no-create-home app
USER 1000
EXPOSE 8080
CMD ["sh", "-c", "exec python -m uvicorn ${SERVICE}.app:app --host 0.0.0.0 --port 8080 --log-level warning --no-access-log"]
