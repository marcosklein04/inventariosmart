"""Servidor para las pruebas por HTTP: `python -m pruebas.servidor`. Imprime el puerto que le tocó."""

import os
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

os.environ["DJANGO_SETTINGS_MODULE"] = "pruebas.settings"


class Servidor(ThreadingMixIn, WSGIServer):
    daemon_threads = True
    request_queue_size = 128


class Callado(WSGIRequestHandler):
    def log_message(self, *args):
        pass

    def address_string(self):
        return self.client_address[0]


if __name__ == "__main__":
    from config.wsgi import application

    servidor = make_server("127.0.0.1", 0, application, Servidor, Callado)
    print(f"puerto {servidor.server_port}", flush=True)
    servidor.serve_forever()
