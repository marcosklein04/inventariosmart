"""Identidad, alta del comercio y onboarding."""

import re

from inventario import tenant
from inventario.models import Usuario

from .base import Prueba, persona

UUID_V4 = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")


class Auth(Prueba):
    @classmethod
    def preparar(cls):
        cls.carlos = persona("carlos")
        cls.google = persona("google")  # simula ingreso con Google (mismo verificador)

    def me(self, quien, espera=200):
        return self.get("/me", quien, espera=espera)

    def test_01_cp_11_1c_sin_token_responde_401_no_autenticado(self):
        self.assertEqual(self.get("/me", espera=401).json()["code"], "NO_AUTENTICADO")

    def test_02_cp_11_1c_token_alterado_responde_401_no_autenticado(self):
        r = self.get("/me", headers={"Authorization": "Bearer cualquier-cosa"}, espera=401)
        self.assertEqual(r.json()["code"], "NO_AUTENTICADO")

    def test_03_cp_11_2_primer_ingreso_crea_comercio_free_y_duenio_con_onboarding(self):
        r = self.me(self.carlos).json()
        self.assertIncluye(
            r,
            {
                "rol": "DUENIO",
                "plan": "FREE",
                "onboardingPendiente": True,
                "usuario": {
                    "email": self.carlos.email,
                    "rol": "DUENIO",
                    "activo": True,
                    "estado": "ACTIVO",
                },
                "comercio": {
                    "plan": "FREE",
                    "onboardingPendiente": True,
                    "moneda": "ARS",
                    "ivaDefault": "21",
                },
            },
        )
        self.assertIn("Comercio de", r["comercio"]["nombre"])
        # CP-11.5d: identificadores UUID v4
        self.assertRegex(r["usuario"]["id"], UUID_V4)
        self.assertRegex(r["comercio"]["id"], UUID_V4)

    def test_04_cp_11_1_y_11_1b_ingresos_posteriores_devuelven_el_mismo_comercio(self):
        a, b = self.me(self.carlos).json(), self.me(self.carlos).json()
        self.assertEqual(b["comercio"]["id"], a["comercio"]["id"])
        self.assertEqual(b["usuario"]["id"], a["usuario"]["id"])

    def test_05_cp_11_2b_tres_ingresos_simultaneos_no_duplican_comercio(self):
        respuestas = self.a_la_vez(*[lambda: self.me(self.google)] * 3)
        self.assertEqual(len({r.json()["comercio"]["id"] for r in respuestas}), 1)
        with tenant.como_sistema():
            self.assertEqual(Usuario.todos.filter(email=self.google.email).count(), 1)

    def test_06_cp_11_2c_onboarding_fija_el_nombre_y_cierra_el_pendiente(self):
        r = self.post(
            "/me/onboarding", self.carlos, {"nombreComercio": "  Repuestos Carlos  "}, espera=200
        ).json()
        self.assertEqual(r["comercio"]["nombre"], "Repuestos Carlos")
        self.assertIs(r["onboardingPendiente"], False)
        otra = self.me(self.carlos).json()
        self.assertEqual(otra["comercio"]["nombre"], "Repuestos Carlos")
        self.assertIs(otra["onboardingPendiente"], False)

    def test_07_cp_11_2c_nombre_vacio_responde_400_validacion(self):
        r = self.post("/me/onboarding", self.carlos, {"nombreComercio": ""}, espera=400)
        self.assertEqual(r.json()["code"], "VALIDACION")

    def test_08_cp_11_2d_el_duenio_edita_cuit_e_iva_y_get_comercio_los_devuelve(self):
        r = self.patch(
            "/comercio", self.carlos, {"cuit": "20123456789", "ivaDefault": 10.5}, espera=200
        ).json()
        self.assertIncluye(
            r, {"nombre": "Repuestos Carlos", "cuit": "20123456789", "ivaDefault": "10.5"}
        )
        r = self.get("/comercio", self.carlos, espera=200).json()
        self.assertEqual(r["cuit"], "20123456789")
        malo = self.patch("/comercio", self.carlos, {"cuit": "20-12345678-9"}, espera=400).json()
        self.assertIn("cuit", malo["details"])

    def test_09_cp_11_6_usuario_dado_de_baja_recibe_403_aunque_su_token_sea_valido(self):
        with tenant.como_sistema():
            Usuario.todos.filter(email=self.google.email).update(activo=False)
        r = self.me(self.google, espera=403).json()
        self.assertEqual(r["code"], "SIN_PERMISO")
        self.assertRegex(r["message"], "baja")

    def test_10_cp_11_2e_sin_verificar_el_email_no_se_crea_el_comercio(self):
        nora = persona("nora")
        sin_verificar = {"Authorization": f"Bearer simnv:{nora.uid}:{nora.email}"}
        r = self.get("/me", headers=sin_verificar, espera=409).json()
        self.assertEqual(r["code"], "EMAIL_SIN_VERIFICAR")
        with tenant.como_sistema():
            self.assertFalse(Usuario.todos.filter(email=nora.email).exists())
        self.me(nora)
        # Quien ya entró no pierde el acceso.
        self.get("/me", headers=sin_verificar, espera=200)
