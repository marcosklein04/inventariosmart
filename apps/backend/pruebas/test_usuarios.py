"""Permisos, invitaciones y plan."""

from inventario import tenant
from inventario.models import Comercio

from .base import Prueba, persona


class Usuarios(Prueba):
    @classmethod
    def preparar(cls):
        cls.duenio = persona("duenio")
        cls.ana = persona("ana")  # será invitada como EMPLEADO
        cls.luis = persona("luis")  # será invitado como CONTADOR
        cls.comercio_id = cls.get("/me", cls.duenio).json()["comercio"]["id"]

    def plan(self, plan):
        with tenant.como_sistema():
            Comercio.objects.filter(id=self.comercio_id).update(plan=plan)

    def invitar(self, quien, rol, email=None, espera=201):
        datos = {"email": email or quien.email, "rol": rol}
        return self.post("/users", self.duenio, datos, espera=espera).json()

    def editar(self, id, datos, quien=None, espera=200):
        return self.patch(f"/users/{id}", quien or self.duenio, datos, espera=espera).json()

    def me(self, quien, espera=200):
        return self.get("/me", quien, espera=espera).json()

    def test_01_cp_11_7_en_plan_free_la_invitacion_responde_402_plan_requerido(self):
        r = self.invitar(self.ana, "EMPLEADO", espera=402)
        self.assertIncluye(r, {"code": "PLAN_REQUERIDO", "details": {"planMinimo": "PRO"}})

    def test_02_cp_11_7b_y_11_3_con_plan_pro_la_invitacion_se_crea_como_invitado(self):
        self.plan("PRO")
        r = self.invitar(self.ana, "EMPLEADO", self.ana.email.upper())
        self.assertIncluye(r, {"email": self.ana.email, "rol": "EMPLEADO", "estado": "INVITADO"})
        type(self).ana_id = r["id"]
        emails = {u["email"] for u in self.get("/users", self.duenio, espera=200).json()}
        self.assertGreaterEqual(emails, {self.duenio.email, self.ana.email})

    def test_03_cp_11_3e_un_email_ya_en_uso_responde_409_conflicto(self):
        self.assertEqual(self.invitar(self.ana, "CONTADOR", espera=409)["code"], "CONFLICTO")

    def test_04_cp_11_3g_sin_verificar_el_email_no_se_toma_la_invitacion(self):
        # Quien conoce el email invitado puede crear una cuenta de Firebase con él.
        r = self.get(
            "/me",
            headers={"Authorization": f"Bearer simnv:uid-intrusa-{self.ana.uid}:{self.ana.email}"},
            espera=409,
        )
        self.assertEqual(r.json()["code"], "EMAIL_SIN_VERIFICAR")
        lista = self.get("/users", self.duenio, espera=200).json()
        self.assertEqual(next(u for u in lista if u["id"] == self.ana_id)["estado"], "INVITADO")

    def test_05_cp_11_3b_la_invitada_entra_al_comercio_que_la_invito(self):
        r = self.me(self.ana)
        self.assertEqual(r["comercio"]["id"], self.comercio_id)
        self.assertEqual(r["rol"], "EMPLEADO")
        self.assertEqual(r["usuario"]["estado"], "ACTIVO")

    def test_06_cp_11_4_empleado_no_accede_a_la_configuracion_ni_a_usuarios(self):
        r = self.get("/comercio", self.ana, espera=403)
        self.assertEqual(r.json()["code"], "SIN_PERMISO")
        self.patch("/comercio", self.ana, {"nombre": "Hack"}, espera=403)

    def test_07_cp_11_3f_empleado_no_lista_invita_ni_modifica_usuarios(self):
        self.get("/users", self.ana, espera=403)
        self.post("/users", self.ana, {"email": self.luis.email, "rol": "EMPLEADO"}, espera=403)
        self.editar(self.ana_id, {"rol": "DUENIO"}, self.ana, espera=403)

    def test_08_cp_11_4b_empleado_no_ve_costos_ni_margenes_ni_anidados(self):
        r = self.get("/_test/sensible", self.ana, espera=200).json()
        self.assertEqual(
            r,
            {
                "nombre": "Filtro Aire FA-220",
                "precioVenta": "3900.00",
                "proveedor": {"nombre": "AutoParts"},
                "historial": [{"fecha": "2026-09-01"}],
            },
        )
        completo = self.get("/_test/sensible", self.duenio, espera=200).json()
        self.assertEqual(completo["costo"], "2340.00")

    def test_09_cp_11_4c_contador_lee_el_comercio_pero_no_lo_modifica(self):
        type(self).luis_id = self.invitar(self.luis, "CONTADOR")["id"]
        self.me(self.luis)
        self.get("/comercio", self.luis, espera=200)
        r = self.patch("/comercio", self.luis, {"nombre": "Otro"}, espera=403).json()
        self.assertEqual(r["code"], "SIN_PERMISO")

    def test_10_cp_11_3c_y_11_4d_el_cambio_de_rol_aplica_en_la_siguiente_solicitud(self):
        self.editar(self.ana_id, {"rol": "CONTADOR"})
        self.assertEqual(self.me(self.ana)["rol"], "CONTADOR")
        self.get("/comercio", self.ana, espera=200)

    def test_11_cp_11_3c_desactivar_y_reactivar(self):
        self.editar(self.luis_id, {"activo": False})
        self.me(self.luis, espera=403)
        self.editar(self.luis_id, {"activo": True})
        self.me(self.luis)

    def test_12_cp_11_7c_en_plan_free_no_se_reactiva_a_nadie_por_encima_del_limite(self):
        self.editar(self.ana_id, {"activo": False})
        self.plan("FREE")
        r = self.editar(self.ana_id, {"activo": True}, espera=402)
        self.assertEqual(r["code"], "PLAN_REQUERIDO")
        self.plan("PRO")
        self.editar(self.ana_id, {"activo": True})

    def test_13_cp_11_3d_el_unico_duenio_activo_no_puede_degradarse_ni_darse_de_baja(self):
        yo = self.me(self.duenio)["usuario"]["id"]
        r = self.editar(yo, {"rol": "EMPLEADO"}, espera=400)
        self.assertEqual(r["code"], "VALIDACION")
        self.assertRegex(r["message"], "dueño")
        self.editar(yo, {"activo": False}, espera=400)

        # Con un segundo dueño, sí puede.
        self.editar(self.ana_id, {"rol": "DUENIO"})
        self.editar(yo, {"rol": "CONTADOR"})
        self.assertEqual(self.me(self.duenio)["rol"], "CONTADOR")

    def test_14_patch_con_id_inexistente_responde_404_y_con_body_vacio_400(self):
        self.editar("00000000-0000-4000-8000-000000000000", {"activo": False}, self.ana, espera=404)
        self.editar(self.luis_id, {}, self.ana, espera=400)
