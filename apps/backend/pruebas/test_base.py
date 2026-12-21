"""API base: salud, límite de pedidos y formato de errores."""

from .base import Prueba, persona


class Base(Prueba):
    def test_1_salud(self):
        r = self.get("/health").json()
        self.assertIncluye(r, {"status": "ok", "db": "ok"})
        self.assertIsInstance(r["timestamp"], str)

    def test_2_detras_del_proxy_el_limite_se_cuenta_por_cliente(self):
        def restantes(ip):
            r = self.get("/health", headers={"X-Forwarded-For": ip})
            return int(r.headers["x-ratelimit-remaining-global"])

        primero = restantes("203.0.113.1")
        self.assertEqual(restantes("203.0.113.1"), primero - 1)
        self.assertEqual(restantes("203.0.113.2"), primero)

    def test_3_ruta_inexistente(self):
        r = self.get("/ruta-inexistente", persona("carlos"), espera=404).json()
        self.assertEqual(r["code"], "NO_ENCONTRADO")
        self.assertEqual(set(r), {"code", "message"})

    def test_4_cuerpo_invalido_nombra_el_campo(self):
        r = self.post(
            "/me/onboarding", persona("carlos"), {"nombreComercio": " "}, espera=400
        ).json()
        self.assertEqual(r["code"], "VALIDACION")
        self.assertIn("nombreComercio", r["details"])
