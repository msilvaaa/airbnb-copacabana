from http.server import BaseHTTPRequestHandler
from scripts.mercado import update,path
import json

class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        db=json.loads(path.read_text())
        db['errors']=update(db)
        self.send_response(200)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.end_headers()
        self.wfile.write(json.dumps(db).encode())
