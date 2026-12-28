def send_email(to: str, subject: str, body: str, *, reply_to: str) -> None:
    print(f"to={to} reply={reply_to} subject={subject} bytes={len(body)}")
