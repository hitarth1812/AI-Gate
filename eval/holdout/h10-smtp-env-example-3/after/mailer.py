import os
import smtplib


def connect() -> smtplib.SMTP:
    client = smtplib.SMTP(os.environ["SMTP_HOST"], 587)
    client.starttls()
    password = os.environ["SMTP_PASSWORD"]
    client.login(os.environ["SMTP_USER"], password)
    return client
