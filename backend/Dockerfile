FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
RUN useradd --system --uid 10001 --user-group cctv && mkdir /data /recordings /recordings-store && chown cctv /data /recordings /recordings-store
# /data: brands added in the wizard; /recordings: staging for automatic recording; /recordings-store: local storage
USER cctv

EXPOSE 9000
# Port 9000 is deliberately outside the device probe allow-list.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "9000", "--proxy-headers", "--forwarded-allow-ips", "*"]
