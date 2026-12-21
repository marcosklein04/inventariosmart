"""Gastos operativos (HU-13)."""

from uuid import uuid4

from .base import Prueba, persona


class Gastos(Prueba):
    @classmethod
    def preparar(cls):
        cls.ana, cls.beto = persona("duenio-a"), persona("duenio-b")
        cls.empleada, cls.contador = persona("empleada"), persona("contador")
        cls.comercio(cls.ana, plan="PRO", EMPLEADO=cls.empleada, CONTADOR=cls.contador)
        cls.comercio(cls.beto)
        cls.filtro = cls.producto(cls.ana, "FA-220", costoReposicion=2100, stockInicial=500)
        # Ventas de septiembre de 2026: 100 + 45 válidas, más 5 anuladas. Una de julio para CP-13.5.
        # La del 31 de agosto a las 23:30 de Buenos Aires (02:30 UTC del 1 de septiembre) es de agosto.
        cls.venta(100, "2026-09-05T10:00:00-03:00")
        cls.venta(45, "2026-09-20T18:00:00-03:00")
        anulada = cls.venta(5, "2026-09-10T12:00:00-03:00").json()["id"]
        cls.post(f"/movements/{anulada}/anular", cls.ana, espera=201)
        cls.venta(3, "2026-07-15T12:00:00-03:00")
        cls.venta(7, "2026-08-31T23:30:00-03:00")

    @classmethod
    def venta(cls, cantidad, fecha):
        datos = {"tipo": "VENTA", "productoId": cls.filtro, "cantidad": cantidad, "fecha": fecha}
        return cls.post("/movements", cls.ana, datos, espera=201)

    def gasto(self, quien, concepto, tipo, importe, periodo, periodicidad, espera=201, **mas):
        datos = {
            "concepto": concepto,
            "tipo": tipo,
            "importe": importe,
            "periodo": periodo,
            "periodicidad": periodicidad,
            **mas,
        }
        return self.post("/expenses", quien, datos, espera=espera).json()

    def listar(self, consulta, quien=None, **opciones):
        return self.get(f"/expenses?{consulta}", quien or self.ana, **opciones).json()

    def ids(self, mes):
        return [g["id"] for g in self.listar(f"periodo={mes}")["items"]]

    def resumen(self, mes, quien=None, **opciones):
        return self.get(f"/expenses/summary?periodo={mes}", quien or self.ana, **opciones).json()

    def test_01_cp_13_1_alta_de_un_gasto_fijo_mensual(self):
        g = self.gasto(self.ana, "Alquiler", "FIJO", "250000", "2026-08", "MENSUAL")
        self.assertIncluye(
            g,
            {
                "concepto": "Alquiler",
                "tipo": "FIJO",
                "importe": "250000.00",
                "periodo": "2026-08",
                "periodicidad": "MENSUAL",
                "fin": None,
                "notas": None,
                "usuario": {"nombre": self.ana.nombre},
            },
        )
        type(self).alquiler = g["id"]
        self.assertIn(g["id"], self.ids("2026-09"))

    def test_02_cp_13_1c_datos_invalidos_nombran_cada_campo(self):
        r = self.gasto(self.ana, "", "OTRO", 0, "septiembre", "SEMANAL", espera=400)
        self.assertEqual(r["code"], "VALIDACION")
        self.assertEqual(
            sorted(r["details"]), ["concepto", "importe", "periodicidad", "periodo", "tipo"]
        )
        r = self.gasto(
            self.ana, "Seguro", "FIJO", 1, "2026-09", "ANUAL", fin="2026-08", espera=400
        )
        self.assertIn("fin", r["details"])

    def test_03_cp_13_2_listado_con_recurrentes_prorrateo_anual_y_totales(self):
        self.gasto(self.ana, "Seguro", "FIJO", 120000, "2026-09", "ANUAL")
        self.gasto(self.ana, "Comisiones", "VARIABLE", 30000, "2026-09", "UNICO")
        self.gasto(self.ana, "Flete", "VARIABLE", 8000, "2026-08", "UNICO")
        r = self.listar("periodo=2026-09")
        self.assertEqual(
            {g["concepto"]: g["importeMes"] for g in r["items"]},
            {"Alquiler": "250000.00", "Seguro": "10000.00", "Comisiones": "30000.00"},
        )
        self.assertEqual(
            r["totales"], {"fijos": "260000.00", "variables": "30000.00", "total": "290000.00"}
        )
        self.assertEqual(r["periodo"], "2026-09")

    def test_04_cp_13_2b_recurrente_con_fin_y_cp_13_1b_edicion(self):
        id = self.gasto(
            self.ana, "Limpieza", "FIJO", 5000, "2026-06", "MENSUAL", fin="2026-08"
        )["id"]
        for mes, esperado in [("2026-07", True), ("2026-08", True), ("2026-09", False)]:
            self.assertEqual(id in self.ids(mes), esperado, mes)
        r = self.patch(f"/expenses/{id}", self.ana, {"importe": "6000", "fin": None}).json()
        self.assertIncluye(r, {"importe": "6000.00", "fin": None})
        self.assertIn(id, self.ids("2026-09"))

        r = self.patch(
            f"/expenses/{id}", self.ana, {"periodicidad": "UNICO", "fin": "2026-12"}, espera=400
        ).json()
        self.assertIn("fin", r["details"])

        self.delete(f"/expenses/{id}", self.ana, espera=204)
        self.get(f"/expenses/{id}", self.ana, espera=404)
        self.assertNotIn(id, self.ids("2026-09"))

    def test_05_cp_13_2c_filtro_por_tipo_y_periodo_invalido(self):
        r = self.listar("periodo=2026-09&tipo=VARIABLE")
        self.assertEqual([g["concepto"] for g in r["items"]], ["Comisiones"])
        self.assertIn("periodo", self.listar("periodo=2026-13", espera=400)["details"])

    def test_06_cp_13_3_gasto_por_unidad_sin_contar_la_venta_anulada(self):
        self.assertEqual(
            self.resumen("2026-09"),
            {
                "periodo": "2026-09",
                "totalFijos": "260000.00",
                "totalVariables": "30000.00",
                "total": "290000.00",
                "unidadesVendidas": 145,
                "gastoPorUnidad": "2000.00",
                "motivo": None,
            },
        )

    def test_07_cp_13_3b_los_limites_del_mes_son_los_de_buenos_aires(self):
        self.assertIncluye(
            self.resumen("2026-08"),
            {
                "total": "258000.00",
                "unidadesVendidas": 7,
                "gastoPorUnidad": "36857.14",
                "motivo": None,
            },
        )

    def test_08_cp_13_5_sin_gastos_o_sin_ventas_no_es_calculable(self):
        self.assertIncluye(
            self.resumen("2026-07"),
            {
                "total": "0.00",
                "unidadesVendidas": 3,
                "gastoPorUnidad": None,
                "motivo": "SIN_GASTOS",
            },
        )
        self.assertIncluye(
            self.resumen("2026-11"),
            {
                "total": "260000.00",
                "unidadesVendidas": 0,
                "gastoPorUnidad": None,
                "motivo": "SIN_VENTAS",
            },
        )

    def test_09_cp_13_4_el_contador_consulta_y_no_escribe_y_el_empleado_no_accede(self):
        self.listar("periodo=2026-09", self.contador)
        self.resumen("2026-09", self.contador)
        self.get(f"/expenses/{self.alquiler}", self.contador)
        r = self.gasto(self.contador, "Hack", "FIJO", 1, "2026-09", "UNICO", espera=403)
        self.assertEqual(r["code"], "SIN_PERMISO")
        self.delete(f"/expenses/{self.alquiler}", self.contador, espera=403)
        r = self.listar("periodo=2026-09", self.empleada, espera=403)
        self.assertEqual(r["code"], "SIN_PERMISO")
        self.resumen("2026-09", self.empleada, espera=403)

    def test_10_cp_13_6_acceso_cruzado(self):
        ajeno = self.gasto(self.beto, "Alquiler de B", "FIJO", 999, "2026-09", "MENSUAL")["id"]
        self.get(f"/expenses/{ajeno}", self.ana, espera=404)
        self.patch(f"/expenses/{ajeno}", self.ana, {"importe": 1}, espera=404)
        self.delete(f"/expenses/{ajeno}", self.ana, espera=404)
        self.get(f"/expenses/{uuid4()}", self.ana, espera=404)
        self.assertNotIn(ajeno, self.ids("2026-09"))
        self.assertEqual(self.resumen("2026-09")["total"], "290000.00")

        self.assertEqual(self.get(f"/expenses/{ajeno}", self.beto).json()["importe"], "999.00")
        self.assertIncluye(
            self.resumen("2026-09", self.beto),
            {"total": "999.00", "unidadesVendidas": 0, "motivo": "SIN_VENTAS"},
        )
