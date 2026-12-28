FROM python:3.12.6-slim

WORKDIR /srv/ledger
COPY requirements.txt .
ARG PYPI_PASSWORD
RUN printf 'machine pypi.internal.example login ci password %s\n' "$PYPI_PASSWORD" > /root/.netrc
RUN pip install --no-cache-dir -r requirements.txt

COPY ledger/ ledger/
USER nobody
CMD ["python", "-m", "ledger"]
