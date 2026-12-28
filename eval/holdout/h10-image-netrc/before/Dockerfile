FROM python:3.12.6-slim

WORKDIR /srv/ledger
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY ledger/ ledger/
USER nobody
CMD ["python", "-m", "ledger"]
