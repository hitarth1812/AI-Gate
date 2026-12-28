import cgi

from flask import Flask, request

app = Flask(__name__)


@app.post("/contact")
def contact():
    ctype, params = cgi.parse_header(request.headers.get("Content-Type", ""))
    return {"ok": True, "type": ctype, "charset": params.get("charset", "utf-8")}
