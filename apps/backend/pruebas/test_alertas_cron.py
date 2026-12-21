"""La tarea diaria de alertas (`manage.py alertas`)."""

import re
from io import StringIO

from django.core.management import call_command
from unittest import mock

from inventario import tenant
from inventario.alertas import services

from .base import Prueba, persona


class AlertasCron(Prueba):
    @classmethod
    def preparar(cls):
        cls.pro, cls.premium, cls.libre = (
            cls.comercio(persona(n), plan=p) for n, p in
            [("pro", "PRO"), ("premium", "PREMIUM"), ("libre", "FREE")]
        )  # fmt: skip

    def test_01_recorre_solo_pro_y_premium_con_el_contexto_de_cada_uno_y_tolera_fallos(self):
        contextos = []

        def recalcular():
            t = tenant.requerido()
            contextos.append(f"{t.comercio_id}:{t.plan}")
            if str(t.comercio_id) == self.premium:
                raise RuntimeError("falla simulada")
            return {"creadas": 2, "actualizadas": 0, "resueltas": 0}

        salida = StringIO()
        with (
            mock.patch.object(services, "recalcular", recalcular),
            self.assertLogs("inventario.tareas", "WARNING"),
        ):
            call_command("alertas", stdout=salida)
        # La base tiene también los comercios de otras pruebas: sólo se miran los de esta.
        propios = [c for c in contextos if c.split(":")[0] in (self.pro, self.premium, self.libre)]
        self.assertEqual(propios, [f"{self.pro}:PRO", f"{self.premium}:PREMIUM"])
        resumen = re.fullmatch(
            r"(\d+) comercios, (\d+) alertas nuevas, (\d+) fallidos\n", salida.getvalue()
        )
        comercios, creadas, fallidos = map(int, resumen.groups())
        self.assertEqual((fallidos, creadas), (1, 2 * comercios))
        self.assertEqual(comercios + fallidos, len(contextos))
