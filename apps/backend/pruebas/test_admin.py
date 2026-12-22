"""Admin de Django: ve todos los comercios, sólo para el personal, y no edita lo de la API."""

from uuid import uuid4

from django.contrib.auth.models import User
from django.test import Client

from inventario import tenant
from inventario.models import Comercio, Producto

from .base import Prueba, persona


class Admin(Prueba):
    def test_ve_todos_los_comercios_y_nada_mas_que_eso(self):
        ana, beto = persona("ana"), persona("beto")
        ids = [self.comercio(ana), self.comercio(beto)]
        self.post(
            "/products",
            ana,
            {"codigo": "A-1", "nombre": "Yerba de Ana", "precioVenta": 10, "costoReposicion": 5,
             "stockInicial": 3, "stockSeguridad": 1},
        )
        with tenant.como_sistema():
            nombres = list(Comercio.objects.filter(id__in=ids).values_list("nombre", flat=True))
            producto = Producto.todos.get(comercio_id=ids[0], codigo="A-1")

        web = Client()
        self.assertEqual(web.get("/api/admin/").status_code, 302)  # sin sesión, al ingreso

        jefe = User.objects.create_superuser(f"jefe-{uuid4().hex[:8]}", "", "x")
        web.force_login(jefe)
        comercios = web.get("/api/admin/inventario/comercio/").content.decode()
        for nombre in nombres:
            self.assertIn(nombre, comercios)
        self.assertIn("Yerba de Ana", web.get("/api/admin/inventario/producto/").content.decode())
        ficha = web.get(f"/api/admin/inventario/producto/{producto.id}/change/")
        self.assertEqual(ficha.status_code, 200)
        self.assertNotIn(b'name="nombre"', ficha.content)  # de lectura
        self.assertEqual(web.get("/api/admin/inventario/producto/add/").status_code, 403)
        self.assertEqual(web.get("/api/estaticos/admin/css/base.css").status_code, 200)
