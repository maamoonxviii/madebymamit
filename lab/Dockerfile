# The lab's own services: simulated staff, IT agent, approver, monitor.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 LAB_ROOT=/app TZ=Europe/Stockholm
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends tzdata && rm -rf /var/lib/apt/lists/*
COPY lab/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
RUN useradd --system --uid 10001 --home /app lab
WORKDIR /app
COPY lab /app/lab
COPY config /app/config
COPY sql /app/sql
USER lab
ENTRYPOINT ["python", "-m", "lab.run"]
