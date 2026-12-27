"""Display a personal Alpaca edition in memory, never through the publisher."""
import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
import webbrowser

from engine import alpaca_feed
from engine import market
from engine import publish
from engine import valuation

WEB = Path(__file__).resolve().parent / "web"
ADDRESS = "127.0.0.1"


def overlay(public, now, live=False):
    publish.validate(public, now)
    if public.get("generation") == "segments-v1":
        return public
    rows = public["companies"]
    if (public["prospects"] != valuation.load("themes.json")["prospects"]
            or {c["ticker"]: (c["price"], c["priceDate"], c["decision"], c["target"], c["reviewDate"]) for c in rows}
            != {c["ticker"]: (c["price"], c["priceDate"], c["decision"], c["target"], c["reviewDate"])
                for c in valuation.load("reviews.json")}
            or {k: v["model"] for k, v in public["valuations"].items()} != valuation.load("assumptions.json")):
        raise ValueError("Review edition mismatch")
    rated = [c for c in rows if c["currency"] == "USD"]
    others = [dict(ticker=p["ticker"], currency="USD", priceDate=p["asOf"])
              for p in public["prospects"] if "." not in p["ticker"]]
    names = {r["ticker"] for r in rated + others}
    screen = public.get("indexScan", {})
    extra = [dict(ticker=t, currency="USD", priceDate=screen["asOf"])
             for row in screen.get("rows", []) for t in row["tickers"] if t not in names]
    if "fund" in public:
        allowed={r["ticker"] for r in public["outlooks"]["nasdaq100"]["rows"]} | set(public["fund"].get("coverage",{}).get("picks",{}))
        if "GOOGL" in allowed:
            allowed.add("GOOG")
        rated,others,extra=([r for r in group if r["ticker"] in allowed] for group in (rated,others,extra))
    bars = alpaca_feed.collect(rated + others + extra, now, live=live)
    if not any(q["status"] == "ok" for q in bars.values()):
        raise ValueError("No confirmed sessions")
    quotes = {**public["market"], **{c["ticker"]: bars[c["ticker"]] for c in rated}}
    private = valuation.build(rows, quotes, now)
    return {**public, **private, "personalAsOf": now.isoformat(),
            "indexPrices": bars,
            "discoveryPrices": {p["ticker"]: bars[p["ticker"]] for p in others}}


def serve(doc):
    files = {"/": ("text/html", (WEB / "index.html").read_bytes()),
             "/app.js": ("application/javascript", (WEB / "app.js").read_bytes()),
             "/styles.css": ("text/css", (WEB / "styles.css").read_bytes()),
             "/data.json": ("application/json", json.dumps(doc, allow_nan=False).encode())}

    class View(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path).path
            if (path not in files or self.headers.get("Host") != endpoint
                    or self.headers.get("Origin", origin) != origin
                    or self.headers.get("Sec-Fetch-Site", "none") not in ("none", "same-origin")):
                self.send_error(403)
                return
            mime, body = files[path]
            self.send_response(200)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with HTTPServer((ADDRESS, 0), View) as server:
        endpoint = ADDRESS + ":" + str(server.server_port)
        origin = "http:" + "//" + endpoint
        print("Private session, stop with Ctrl+C", origin, flush=True)
        webbrowser.open(origin)
        server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Use the live asset catalogue and calendar. Read only.")
    args = parser.parse_args()
    if not all(os.environ.get(k) for k in ("APCA_API_KEY_ID", "APCA_API_SECRET_KEY")):
        raise SystemExit("Set both Alpaca environment variables outside the repository first.")
    try:
        data = publish.hosted_previous()
        if not data:
            raise ValueError()
        doc = overlay(data, datetime.now(timezone.utc), live=args.live)
    except Exception:
        raise SystemExit("No private refresh. Check the published version, API access and the last completed US session.") from None
    finally:
        for name in ("APCA_API_KEY_ID", "APCA_API_SECRET_KEY"):
            os.environ.pop(name, None)
    try:
        serve(doc)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
