# The traffic generator uses only the standard library, so its image stays small.
FROM python:3.12-alpine
ENV PYTHONUNBUFFERED=1
COPY sample-services/traffic.py /app/traffic.py
RUN adduser -D -u 1000 app
USER 1000
CMD ["python", "/app/traffic.py"]
