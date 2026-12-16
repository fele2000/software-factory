from http.server import HTTPServer

from blackjack.web.server import Handler

server = HTTPServer(("127.0.0.1", 8000), Handler)
print("Blackjack running at http://127.0.0.1:8000/")
server.serve_forever()
