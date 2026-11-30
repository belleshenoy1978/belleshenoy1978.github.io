"""Local preview that behaves like GitHub Pages: /202604 serves site/202604.html."""
import http.server, os, sys
ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "site")
class H(http.server.SimpleHTTPRequestHandler):
    def __init__(s, *a, **k): super().__init__(*a, directory=ROOT, **k)
    def send_head(s):
        p = s.path.split("?")[0].split("#")[0]
        if p != "/" and not os.path.splitext(p)[1] and os.path.isfile(os.path.join(ROOT, p.strip("/") + ".html")):
            s.path = p + ".html"
        elif p != "/" and not os.path.exists(os.path.join(ROOT, p.strip("/"))):
            s.send_response(404); s.send_header("Content-Type", "text/html; charset=utf-8"); s.end_headers()
            s.wfile.write(open(os.path.join(ROOT, "404.html"), "rb").read()); return None
        return super().send_head()
port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
print("Preview: http://localhost:%d" % port)
http.server.ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
