"""Comando demo: llena un comercio vacío y nunca uno con datos."""

from io import StringIO

from django.core.management import CommandError, call_command

from inventario import tenant
from inventario.models import Comercio

from .base import Prueba, persona


class Demo(Prueba):
    def test_llena_un_comercio_vacio_y_no_repite(self):
        ana = persona("ana")
        id = self.comercio(ana)
        call_command("demo", ana.email, stdout=StringIO())

        with tenant.como_sistema():
            self.assertEqual(Comercio.objects.get(id=id).plan, "PREMIUM")
        panel = self.get("/dashboard", ana).json()
        self.assertGreater(panel["ventas"]["unidadesVendidas"], 0)
        self.assertGreater(panel["stock"]["productosActivos"], 10)
        self.assertGreater(panel["alertas"]["sinStock"]["total"], 0)

        with self.assertRaises(CommandError):
            call_command("demo", ana.email)

    def test_email_desconocido(self):
        with self.assertRaises(CommandError):
            call_command("demo", "nadie@ejemplo.test")
