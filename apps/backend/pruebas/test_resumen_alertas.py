"""El resumen de alertas por correo (HU-06 criterio 3)."""

from django.core import mail

from inventario import tenant
from inventario.alertas import services
from inventario.models import Alerta, Comercio

from .base import Prueba, persona


class ResumenAlertas(Prueba):
    @classmethod
    def preparar(cls):
        cls.carlos, cls.kiosco = persona("carlos"), persona("kiosco")
        for quien, nombre in [(cls.carlos, "Repuestos Carlos"), (cls.kiosco, "Kiosco")]:
            id = cls.comercio(quien, plan="PRO")
            with tenant.como_sistema():
                Comercio.objects.filter(id=id).update(nombre=nombre)
        cls.filtro = cls.producto(cls.carlos, "FA-220", nombre="Filtro <Aire>")
        cls.bateria = cls.producto(cls.carlos, "BT-12", nombre="Batería 12V")
        cls.yerba = cls.producto(cls.kiosco, "YE-1", nombre="Yerba")

    def notificar(self, quien, *alertas):
        """El correo que sale a los dueños con estas alertas: (producto, stock, cobertura,
        sugerido, severidad)."""
        with self.dentro_de(quien):
            comercio = Comercio.objects.get()
            ids = [
                Alerta.todos.create(
                    comercio=comercio,
                    producto_id=producto,
                    stock=stock,
                    velocidad_diaria=1,
                    dias_cobertura=cobertura,
                    punto_reposicion=1,
                    umbral=1,
                    lead_time_dias=7,
                    dias_anticipacion=3,
                    cantidad_sugerida=sugerido,
                    severidad=severidad,
                ).id
                for producto, stock, cobertura, sugerido, severidad in alertas
            ]
            services._notificar(comercio, ids)
        (correo,) = mail.outbox
        self.assertEqual(correo.to, [quien.email])
        return correo

    def test_01_asunto_filas_y_enlace_a_la_web(self):
        with self.settings(WEB_URL="https://inventariosmart.example/"):
            c = self.notificar(
                self.carlos,
                (self.filtro, 18, 9, 56, "PROXIMA"),
                (self.bateria, 1, 0, 12, "CRITICA"),
            )
        self.assertEqual(
            c.subject, "InventarioSmart · 2 productos para reponer en Repuestos Carlos"
        )
        html = c.alternatives[0][0]
        for trozo in [
            "FA-220 · Filtro &lt;Aire&gt;",
            ">18<",
            "9 días",
            ">56<",
            "se agota hoy",
            "Crítica",
            'href="https://inventariosmart.example/alertas"',
        ]:
            self.assertIn(trozo, html)
        fila = "- FA-220 · Filtro <Aire>: stock 18, cobertura 9 días, sugerido 56"
        fila += " (Próxima al quiebre)"
        self.assertIn(fila, c.body)
        self.assertIn("Ver alertas: https://inventariosmart.example/alertas", c.body)

    def test_02_singular_con_una_sola_alerta_y_cobertura_desconocida(self):
        c = self.notificar(self.kiosco, (self.yerba, 3, None, 10, "PROXIMA"))
        self.assertEqual(c.subject, "InventarioSmart · 1 producto para reponer en Kiosco")
        self.assertIn("cobertura sin ventas recientes", c.body)
