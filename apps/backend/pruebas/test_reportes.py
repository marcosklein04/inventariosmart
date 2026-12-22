"""Reportes semanales de rentabilidad (HU-09) y la tarea de los lunes que los genera."""

from unittest import mock

from django.core import mail

from inventario import correo, tenant, tiempo
from inventario.reportes import services as reportes

from .base import Prueba, persona


class Reportes(Prueba):
    @classmethod
    def preparar(cls):
        cls.ana, cls.beto, cls.free = persona("duenio-a"), persona("duenio-b"), persona("free")
        cls.empleada, cls.contador = persona("empleada"), persona("contador")
        comercio_a = cls.comercio(cls.ana, plan="PRO", EMPLEADO=cls.empleada, CONTADOR=cls.contador)
        comercio_b = cls.comercio(cls.beto, plan="PRO")
        cls.comercio(cls.free)
        # Comercios de esta suite: la tarea se acota a ellos porque la base es compartida.
        cls.propios = [comercio_a, comercio_b]
        cls.prod, cls.prov = {}, {}
        # CP-09.1: semana 2026-W38 (14 al 20/9) con 30 FA-220 (neto 3.223,14, costo 2.100) y
        # 10 AM-1L (neto 1.652,89, costo 900); gasto único de 100.000 en septiembre.
        cls.prod["FA-220"] = cls.crear(cls.ana, "FA-220", 3900, 2100, 30)
        cls.prod["AM-1L"] = cls.crear(cls.ana, "AM-1L", 2000, 900, 10)
        cls.vender(cls.prod["FA-220"], 20, "2026-09-15T15:00:00Z")
        cls.vender(cls.prod["FA-220"], 10, "2026-09-19T15:00:00Z")
        cls.vender(cls.prod["AM-1L"], 10, "2026-09-17T15:00:00Z")
        gasto = {
            "concepto": "Alquiler",
            "tipo": "FIJO",
            "importe": 100000,
            "periodo": "2026-09",
            "periodicidad": "UNICO",
        }
        cls.post("/expenses", cls.ana, gasto, espera=201)

    # --- Ayudas ---

    @classmethod
    def crear(cls, quien, codigo, precio, costo, stock):
        return cls.producto(
            quien,
            codigo,
            precioVenta=precio,
            costoReposicion=costo,
            stockInicial=stock,
            alicuotaIva=21,
        )

    @classmethod
    def vender(cls, producto, cantidad, fecha, quien=None):
        datos = {"tipo": "VENTA", "productoId": producto, "cantidad": cantidad, "fecha": fecha}
        return cls.post("/movements", quien or cls.ana, datos, espera=201)

    def listar(self, consulta="", quien=None, espera=200):
        return self.get(f"/reports/weekly{consulta}", quien or self.ana, espera=espera).json()

    def obtener(self, id, quien=None, espera=200):
        return self.get(f"/reports/weekly/{id}", quien or self.ana, espera=espera).json()

    def generar(self, datos, quien=None, espera=200):
        return self.post("/reports/weekly/generate", quien or self.ana, datos, espera=espera).json()

    def ajustes(self, quien=None, espera=200):
        return self.get("/reports/settings", quien or self.ana, espera=espera).json()

    def cambiar_ajustes(self, datos, quien=None, espera=200):
        return self.patch("/reports/settings", quien or self.ana, datos, espera=espera).json()

    @staticmethod
    def correos_a(direccion):
        return [c for c in mail.outbox if direccion in c.to]

    # --- Pruebas ---

    def test_01_cp_09_1_numeros_y_estrellas_de_la_semana(self):
        r = self.generar({"semana": "2026-W38"})
        type(self).reporte_w38 = r["id"]
        self.assertEqual(r["semana"], "2026-W38")
        self.assertEqual(r["desde"], "2026-09-14T03:00:00.000Z")
        self.assertEqual(r["hasta"], "2026-09-21T03:00:00.000Z")
        c = r["contenido"]
        self.assertEqual(c["mesGastos"], "2026-09")
        self.assertIncluye(
            c["resumen"],
            {
                "unidadesVendidas": 40,
                "ventasNetas": "113223.14",
                "costoVendido": "72000.00",
                "margenBruto": "41223.14",
                "gastoPorUnidad": "2500.00",
                "gastos": "100000.00",
                "margenNeto": "-58776.86",
                "motivo": None,
            },
        )
        self.assertEqual([e["producto"]["codigo"] for e in c["estrellas"]], ["FA-220", "AM-1L"])
        primera, segunda = c["estrellas"]
        self.assertIncluye(primera, {"unidadesVendidas": 30, "margenBrutoSemana": "33694.20"})
        self.assertIncluye(segunda, {"unidadesVendidas": 10, "margenBrutoSemana": "7528.90"})
        # Reporte nuevo con reportes activos: se envía al dueño.
        self.assertTrue(r["enviadoEn"])
        self.assertEqual(r["destinatarios"], [self.ana.email])
        self.assertEqual(len(self.correos_a(self.ana.email)), 1)
        self.assertIn("Tu semana en", self.correos_a(self.ana.email)[0].subject)

    def test_02_cp_09_1b_sin_ventas_en_la_semana_igual_se_genera_y_se_envia(self):
        antes = len(self.correos_a(self.ana.email))
        r = self.generar({"semana": "2026-W30"})
        self.assertIncluye(
            r["contenido"]["resumen"],
            {
                "unidadesVendidas": 0,
                "ventasNetas": "0.00",
                "margenBruto": "0.00",
                "margenBrutoPct": None,
                "margenNeto": None,
                "motivo": "SIN_VENTAS",
            },
        )
        self.assertEqual(r["contenido"]["estrellas"], [])
        self.assertTrue(r["enviadoEn"])
        self.assertEqual(len(self.correos_a(self.ana.email)), antes + 1)

    def test_03_cp_09_1c_variacion_contra_la_semana_anterior(self):
        # W37 (7 al 13/9): 100 unidades de un producto con precio neto 1.000 → 100.000 netos.
        self.prod["PN-1"] = self.crear(self.ana, "PN-1", 1210, 800, 100)
        self.vender(self.prod["PN-1"], 100, "2026-09-10T15:00:00Z")
        r = self.generar({"semana": "2026-W38"})
        self.assertIncluye(
            r["contenido"]["semanaAnterior"],
            {
                "semana": "2026-W37",
                "ventasNetas": "100000.00",
                "unidadesVendidas": 100,
                "variacionVentasPct": "13.22",
            },
        )
        w37 = self.generar({"semana": "2026-W37"})
        self.assertIsNone(w37["contenido"]["semanaAnterior"]["variacionVentasPct"])

    def test_04_cp_09_2_comprar_mas_barato(self):
        for nombre in ("Norte", "Sur"):
            self.prov[nombre.lower()] = self.post(
                "/suppliers", self.ana, {"nombre": nombre}, espera=201
            ).json()["id"]
        fa = self.prod["FA-220"]
        principal = {"proveedorPrincipalId": self.prov["norte"]}
        self.patch(f"/products/{fa}", self.ana, principal, espera=200)
        for proveedor, costo in (("norte", "2340.00"), ("sur", "2000.00")):
            lista = {"items": [{"productoId": fa, "costoNeto": costo}]}
            self.post(f"/suppliers/{self.prov[proveedor]}/prices", self.ana, lista, espera=201)
        contenido = self.generar({"semana": "2026-W38"})["contenido"]
        compra = contenido["oportunidades"]["comprarMasBarato"]
        self.assertEqual(len(compra["items"]), 1)
        self.assertIncluye(
            compra["items"][0],
            {
                "producto": {"codigo": "FA-220"},
                "proveedorActual": "Norte",
                "proveedorSugerido": "Sur",
                "costoActual": "2340.00",
                "costoSugerido": "2000.00",
                "unidades30d": 30,
                "ahorroEstimado": "10200.00",
            },
        )
        self.assertEqual(compra["total"], "10200.00")

    def test_05_cp_09_2b_capital_inmovilizado_y_margen_bajo(self):
        self.prod["ZZ-1"] = self.crear(self.ana, "ZZ-1", 1000, 500, 20)
        self.prod["LB-1"] = self.crear(self.ana, "LB-1", 1210, 900, 3)
        self.prod["OK-1"] = self.crear(self.ana, "OK-1", 1210, 800, 1)
        self.vender(self.prod["LB-1"], 3, "2026-09-18T15:00:00Z")
        self.vender(self.prod["OK-1"], 1, "2026-09-18T16:00:00Z")
        o = self.generar({"semana": "2026-W38"})["contenido"]["oportunidades"]
        self.assertEqual(len(o["capitalInmovilizado"]["items"]), 1)
        self.assertIncluye(
            o["capitalInmovilizado"]["items"][0],
            {"producto": {"codigo": "ZZ-1"}, "stock": 20, "monto": "10000.00"},
        )
        self.assertEqual([i["producto"]["codigo"] for i in o["margenBajo"]["items"]], ["LB-1"])
        self.assertIncluye(
            o["margenBajo"]["items"][0],
            {"margenBrutoPct": "10.00", "unidadesSemana": 3, "monto": "3000.00"},
        )

    def test_06_cp_09_2c_sin_oportunidades_listas_vacias_con_total_0_00(self):
        sano = self.crear(self.beto, "S-1", 1210, 800, 2)
        self.vender(sano, 2, "2026-07-22T15:00:00Z", self.beto)
        r = self.generar({"semana": "2026-W30"}, self.beto)
        self.assertEqual(
            r["contenido"]["oportunidades"],
            {
                "comprarMasBarato": {"items": [], "total": "0.00"},
                "capitalInmovilizado": {"items": [], "total": "0.00"},
                "margenBajo": {"items": [], "total": "0.00"},
            },
        )
        self.assertEqual(r["contenido"]["resumen"]["unidadesVendidas"], 2)

    def test_07_cp_09_3_el_reporte_de_la_ultima_semana_cerrada_llega_solo_al_consultar(self):
        extra = "contadora@ejemplo.test"
        self.cambiar_ajustes({"destinatariosExtra": [extra]}, self.beto)
        type(self).semana = semana = reportes.semana_anterior(reportes.semana_actual())
        fecha = (reportes.rango(semana)[0] + tiempo.DIA).isoformat()
        p = self.crear(self.beto, "UC-1", 1210, 700, 5)
        self.vender(p, 5, fecha, self.beto)
        antes = len(self.correos_a(self.beto.email))
        lista = self.listar("", self.beto)
        reporte = next(r for r in lista["items"] if r["semana"] == semana)
        self.assertTrue(reporte["enviadoEn"])
        self.assertEqual(reporte["unidadesVendidas"], 5)
        detalle = self.obtener(reporte["id"], self.beto)
        self.assertEqual(sorted(detalle["destinatarios"]), sorted([self.beto.email, extra]))
        correos = self.correos_a(self.beto.email)
        self.assertEqual(len(correos), antes + 1)
        correo = correos[-1]
        self.assertEqual(sorted(correo.to), sorted([self.beto.email, extra]))
        self.assertRegex(correo.subject, r"^Tu semana en ")
        self.assertIn("Ventas netas", correo.body)
        self.assertIn("Productos estrella", correo.body)
        self.assertIn("Oportunidades de ahorro", correo.body)
        self.assertIn(f"/reportes/{reporte['id']}", correo.alternatives[0][0])

    def test_08_cp_09_3b_una_sola_vez_y_sin_duplicados(self):
        antes = len(self.correos_a(self.beto.email))
        self.listar("", self.beto)
        reportes.correr(self.semana, id__in=self.propios)
        r = self.generar({"semana": self.semana}, self.beto)
        self.assertTrue(r["enviadoEn"])
        self.assertEqual(len(self.correos_a(self.beto.email)), antes)
        lista = self.listar("", self.beto)["items"]
        self.assertEqual(len([x for x in lista if x["semana"] == self.semana]), 1)

    def test_09_cp_09_3c_sin_proveedor_de_correo_o_con_envio_rechazado_queda_el_motivo(self):
        with self.settings(CORREO_CONFIGURADO=False):
            sin = self.generar({"semana": "2026-W31"}, self.beto)
        self.assertIncluye(sin, {"enviadoEn": None, "motivoNoEnvio": "SIN_PROVEEDOR"})
        with self.correo_rechazado(self.beto.email):
            fallido = self.generar({"semana": "2026-W32"}, self.beto)
        self.assertIncluye(fallido, {"enviadoEn": None, "motivoNoEnvio": "ENVIO_FALLIDO"})
        # Reenvío explícito desde el detalle.
        ruta = f"/reports/weekly/{fallido['id']}/resend"
        reenviado = self.post(ruta, self.beto, espera=200).json()
        self.assertTrue(reenviado["enviadoEn"])
        self.assertIsNone(reenviado["motivoNoEnvio"])

    def test_10_cp_09_3d_con_los_reportes_desactivados_no_se_genera_nada_automaticamente(self):
        self.cambiar_ajustes({"activo": False}, self.beto)
        r = reportes.correr("2026-W33", id__in=self.propios)
        self.assertEqual(r["fallidos"], 0)
        de_b = self.listar("", self.beto)["items"]
        self.assertFalse(any(x["semana"] == "2026-W33" for x in de_b))
        de_a = self.listar("", self.ana)["items"]
        self.assertTrue(any(x["semana"] == "2026-W33" for x in de_a))
        # A pedido sigue funcionando, sin correo.
        antes = len(self.correos_a(self.beto.email))
        pedido = self.generar({"semana": "2026-W33"}, self.beto)
        self.assertIsNone(pedido["enviadoEn"])
        self.assertEqual(len(self.correos_a(self.beto.email)), antes)
        self.cambiar_ajustes({"activo": True}, self.beto)

    def test_11_cp_09_3e_generar_a_pedido_con_reenvio_explicito_y_semana_invalida(self):
        antes = len(self.correos_a(self.ana.email))
        r = self.generar({"semana": "2026-W38", "enviar": True})
        self.assertEqual(r["id"], self.reporte_w38)
        self.assertEqual(len(self.correos_a(self.ana.email)), antes + 1)
        self.assertEqual(self.generar({"semana": "2026-W60"}, espera=400)["code"], "VALIDACION")
        self.generar({"semana": "2026-38"}, espera=400)

    def test_11b_reenviar_y_generar_gastan_el_cupo_diario_de_correos(self):
        reenviar = f"/reports/weekly/{self.reporte_w38}/resend"
        with mock.patch.object(correo, "LIMITE_DIARIO", 1):
            self.post(reenviar, self.ana, espera=200)
            r = self.post(reenviar, self.ana, espera=429).json()
            self.assertEqual(r["code"], "LIMITE_ALCANZADO")
            self.generar({"semana": "2026-W38", "enviar": True}, espera=429)
        self.assertEqual(len(mail.outbox), 1)

    def test_12_cp_09_4_listado_del_mas_reciente_al_mas_antiguo_cursor_y_detalle(self):
        self.generar({"semana": "2026-W36"})
        todos = self.listar("?limit=52")["items"]
        semanas = [x["semana"] for x in todos]
        self.assertEqual(sorted(semanas, reverse=True), semanas)
        fijas = [s for s in semanas if s in ("2026-W36", "2026-W37", "2026-W38")]
        self.assertEqual(fijas, ["2026-W38", "2026-W37", "2026-W36"])
        w38 = next(x for x in todos if x["semana"] == "2026-W38")
        self.assertIncluye(
            w38,
            {
                "id": self.reporte_w38,
                "desde": "2026-09-14T03:00:00.000Z",
                "hasta": "2026-09-21T03:00:00.000Z",
                "ventasNetas": "117223.14",
                "oportunidades": 3,
            },
        )
        self.assertTrue(w38["enviadoEn"])
        p1 = self.listar("?limit=2")
        self.assertEqual(len(p1["items"]), 2)
        self.assertEqual(p1["siguienteCursor"], p1["items"][1]["semana"])
        p2 = self.listar(f"?limit=2&cursor={p1['siguienteCursor']}")
        self.assertLess(p2["items"][0]["semana"], p1["siguienteCursor"])
        detalle = self.obtener(self.reporte_w38)
        self.assertGreater(len(detalle["contenido"]["estrellas"]), 0)
        compra = detalle["contenido"]["oportunidades"]["comprarMasBarato"]
        self.assertEqual(compra["items"][0]["producto"]["codigo"], "FA-220")

    def test_13_cp_09_5_ajustes(self):
        self.cambiar_ajustes({"destinatariosExtra": ["contadora@ejemplo.test"]})
        self.cambiar_ajustes({"activo": False})
        self.assertEqual(
            self.ajustes(), {"activo": False, "destinatariosExtra": ["contadora@ejemplo.test"]}
        )
        malos = [
            {"destinatariosExtra": [f"p{i}@ejemplo.test" for i in range(6)]},
            {"destinatariosExtra": ["no-es-mail"]},
            {"destinatariosExtra": ["a@b.test", "a@b.test"]},
        ]
        for malo in malos:
            r = self.cambiar_ajustes(malo, espera=400)
            self.assertEqual(r["code"], "VALIDACION")
            self.assertIn("destinatariosExtra", r["details"])
        self.cambiar_ajustes({"activo": True, "destinatariosExtra": []})

    def test_14_cp_09_6_plan_free_402_en_todas_las_rutas(self):
        self.assertEqual(self.listar("", self.free, espera=402)["code"], "PLAN_REQUERIDO")
        self.ajustes(self.free, espera=402)
        self.generar({}, self.free, espera=402)

    def test_15_cp_09_6b_roles_contador_consulta_no_opera_empleado_no_accede(self):
        self.listar("", self.contador)
        self.obtener(self.reporte_w38, self.contador)
        self.ajustes(self.contador)
        self.assertEqual(self.generar({}, self.contador, espera=403)["code"], "SIN_PERMISO")
        self.cambiar_ajustes({"activo": False}, self.contador, espera=403)
        self.listar("", self.empleada, espera=403)

    def test_16_cp_09_6c_aislamiento_b_no_ve_los_reportes_de_a(self):
        de_b = self.listar("?limit=52", self.beto)["items"]
        self.assertFalse(any(x["id"] == self.reporte_w38 for x in de_b))
        self.obtener(self.reporte_w38, self.beto, espera=404)
        self.post(f"/reports/weekly/{self.reporte_w38}/resend", self.beto, espera=404)


class Corrida(Prueba):
    """La tarea de los lunes recorre los comercios PRO/PREMIUM con reportes activos."""

    @classmethod
    def preparar(cls):
        personas = {n: persona(n) for n in ("pro", "premium", "free", "inactivo")}
        planes = {"pro": "PRO", "premium": "PREMIUM", "free": "FREE", "inactivo": "PRO"}
        cls.ids = {n: cls.comercio(personas[n], plan=planes[n]) for n in personas}
        cls.patch("/reports/settings", personas["inactivo"], {"activo": False}, espera=200)

    def correr(self, *nombres, falla="PREMIUM"):
        """Corre la tarea acotada a esos comercios; devuelve (resultado, contextos vistos)."""
        vistos = []

        def generar_si_falta(semana):
            t = tenant.requerido()
            vistos.append((str(t.comercio_id), t.plan, semana))
            if t.plan == falla:
                raise RuntimeError("falla simulada")
            return object()

        with mock.patch.object(reportes, "generar_si_falta", generar_si_falta):
            r = reportes.correr("2026-W38", id__in=[self.ids[n] for n in nombres])
        return r, vistos

    def test_01_recorre_los_comercios_pro_premium_activos_con_su_contexto_y_tolera_fallos(self):
        r, vistos = self.correr("pro", "premium", "free", "inactivo")
        self.assertEqual(
            vistos,
            [
                (self.ids["pro"], "PRO", "2026-W38"),
                (self.ids["premium"], "PREMIUM", "2026-W38"),
            ],
        )
        self.assertEqual(r, {"comercios": 2, "generados": 1, "fallidos": 1})

    def test_02_puede_acotarse_a_una_lista_de_comercios(self):
        r, vistos = self.correr("pro", "free")
        self.assertEqual([v[0] for v in vistos], [self.ids["pro"]])
        self.assertEqual(r, {"comercios": 1, "generados": 1, "fallidos": 0})
