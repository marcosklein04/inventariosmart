"""Motor de rentabilidad."""

from urllib.parse import quote

from .base import Prueba, persona

MES = "2026-08"


class Rentabilidad(Prueba):
    @classmethod
    def preparar(cls):
        cls.a, cls.b = persona("duenio-a"), persona("duenio-b")
        cls.empleada, cls.contador = persona("empleada"), persona("contador")
        cls.comercio(cls.a, plan="PRO", EMPLEADO=cls.empleada, CONTADOR=cls.contador)
        cls.comercio(cls.b)
        cls.filtro = cls.crear(cls.a, "FA-220", "Filtro Aire FA-220", 12100, 6000)
        cls.aceite = cls.crear(cls.a, "AM-1L", "Aceite Mineral 1L", 1105, 800, iva=10.5)

    @classmethod
    def crear(cls, quien, codigo, nombre, precio, costo, iva=21):
        return cls.producto(
            quien, codigo, nombre=nombre, precioVenta=precio, costoReposicion=costo,
            alicuotaIva=iva, stockInicial=100,
        )

    @classmethod
    def venta(cls, producto, cantidad, fecha, quien=None):
        datos = {"tipo": "VENTA", "productoId": producto, "cantidad": cantidad, "fecha": fecha}
        return cls.post("/movements", quien or cls.a, datos, espera=201).json()

    def gasto(self, quien, concepto, tipo, importe):
        datos = {"concepto": concepto, "tipo": tipo, "importe": importe, "periodo": MES}
        self.post("/expenses", quien, {**datos, "periodicidad": "UNICO"}, espera=201)

    def listar(self, consulta=f"periodo={MES}", quien=None, espera=200):
        ruta = f"/profitability/products?{consulta}"
        return self.get(ruta, quien or self.a, espera=espera).json()

    def resumen(self, periodo=MES, quien=None, espera=200):
        ruta = f"/profitability/summary?periodo={periodo}"
        return self.get(ruta, quien or self.a, espera=espera).json()

    def fila(self, id, consulta=f"periodo={MES}"):
        return next(i for i in self.listar(consulta)["items"] if i["producto"]["id"] == id)

    def test_01_cp_03_1_y_03_3_margen_bruto_con_la_alicuota_de_cada_producto(self):
        self.assertIncluye(
            self.fila(self.filtro),
            {
                "producto": {"codigo": "FA-220"},
                "precioVenta": "12100.00",
                "alicuotaIva": "21",
                "precioNeto": "10000.00",
                "costoReposicion": "6000.00",
                "margenBruto": "4000.00",
                "margenBrutoPct": "40.00",
                "unidadesVendidas": 0,
                "margenBrutoMes": "0.00",
            },
        )
        self.assertIncluye(
            self.fila(self.aceite),
            {"precioNeto": "1000.00", "margenBruto": "200.00", "margenBrutoPct": "20.00"},
        )

    def test_02_cp_03_2b_sin_gastos_el_neto_no_es_calculable(self):
        r = self.listar()
        self.assertIncluye(
            r, {"periodo": MES, "gastoPorUnidad": None, "motivoNeto": "SIN_GASTOS"}
        )
        for i in r["items"]:
            self.assertIsNone(i["margenNeto"])
            self.assertIsNone(i["margenNetoPct"])
        self.assertIncluye(
            self.resumen(),
            {
                "unidadesVendidas": 0,
                "ventasNetas": "0.00",
                "margenBruto": "0.00",
                "margenBrutoPct": None,
                "gastos": "0.00",
                "margenNeto": None,
                "margenNetoPct": None,
                "motivo": "SIN_GASTOS",
            },
        )

    def test_03_cp_03_2c_con_gastos_pero_sin_ventas(self):
        self.gasto(self.a, "Comisiones", "VARIABLE", 30000)
        self.assertIncluye(self.listar(), {"gastoPorUnidad": None, "motivoNeto": "SIN_VENTAS"})
        self.assertIncluye(
            self.resumen(), {"gastos": "30000.00", "margenNeto": None, "motivo": "SIN_VENTAS"}
        )

    def test_04_cp_03_5_y_03_5c_consolidado_con_ventas_y_gastos_sin_contar_la_anulada(self):
        self.venta(self.filtro, 10, f"{MES}-10T12:00:00-03:00")
        self.venta(self.aceite, 5, f"{MES}-12T12:00:00-03:00")
        anulada = self.venta(self.filtro, 3, f"{MES}-15T12:00:00-03:00")
        self.post(f"/movements/{anulada['id']}/anular", self.a, espera=201)

        self.assertEqual(
            self.resumen(),
            {
                "periodo": MES,
                "unidadesVendidas": 15,
                "ventasNetas": "105000.00",
                "costoVendido": "64000.00",
                "margenBruto": "41000.00",
                "margenBrutoPct": "39.05",
                "gastos": "30000.00",
                "margenNeto": "11000.00",
                "margenNetoPct": "10.48",
                "motivo": None,
            },
        )
        self.assertIncluye(
            self.fila(self.filtro), {"unidadesVendidas": 10, "margenBrutoMes": "40000.00"}
        )

    def test_05_cp_03_2_margen_neto_por_producto_con_el_gasto_por_unidad_del_mes(self):
        # 30000 de gastos / 15 unidades = 2000 por unidad.
        self.assertIncluye(self.listar(), {"gastoPorUnidad": "2000.00", "motivoNeto": None})
        self.assertIncluye(
            self.fila(self.filtro), {"margenNeto": "2000.00", "margenNetoPct": "20.00"}
        )
        self.assertIncluye(
            self.fila(self.aceite), {"margenNeto": "-1800.00", "margenNetoPct": "-180.00"}
        )

    def test_06_cp_03_4_el_margen_se_recalcula_al_cambiar_el_precio_o_el_costo(self):
        self.patch(f"/products/{self.filtro}", self.a, {"precioVenta": 14520}, espera=200)
        proveedor = self.post("/suppliers", self.a, {"nombre": "Norte"}, espera=201).json()
        lista = {"items": [{"productoId": self.filtro, "costoNeto": 7000}]}
        self.post(f"/suppliers/{proveedor['id']}/prices", self.a, lista, espera=201)
        self.assertIncluye(
            self.fila(self.filtro),
            {
                "precioNeto": "12000.00",
                "costoReposicion": "7000.00",
                "margenBruto": "5000.00",
                "margenBrutoPct": "41.67",
            },
        )

    def test_07_cp_03_1b_margen_negativo_y_precio_cero(self):
        caro = self.crear(self.a, "CARO", "Caro de comprar", 1210, 1500)
        gratis = self.crear(self.a, "GRATIS", "Muestra gratis", 0, 600)
        self.assertIncluye(
            self.fila(caro),
            {"precioNeto": "1000.00", "margenBruto": "-500.00", "margenBrutoPct": "-50.00"},
        )
        self.assertIncluye(
            self.fila(gratis),
            {"precioNeto": "0.00", "margenBruto": "-600.00", "margenBrutoPct": None},
        )

    def test_08_cp_03_5b_consolidado_de_un_mes_sin_ventas_ni_gastos(self):
        self.assertIncluye(
            self.resumen("2026-05"),
            {
                "ventasNetas": "0.00",
                "margenBrutoPct": None,
                "margenNeto": None,
                "motivo": "SIN_GASTOS",
            },
        )

    def test_09_cp_03_6_solo_activos_busqueda_y_paginacion_mes_invalido(self):
        baja = self.crear(self.a, "BAJA", "Dado de baja", 100, 50)
        self.delete(f"/products/{baja}", self.a, espera=200)
        esperados = [i["producto"]["id"] for i in self.listar(f"periodo={MES}&limit=100")["items"]]
        self.assertEqual(len(esperados), 4)
        self.assertNotIn(baja, esperados)

        vistos, cursor = [], None
        while True:
            sufijo = f"&cursor={quote(cursor)}" if cursor else ""
            r = self.listar(f"periodo={MES}&limit=2{sufijo}")
            vistos += [i["producto"]["id"] for i in r["items"]]
            cursor = r["siguienteCursor"]
            if not cursor:
                break
        self.assertEqual(vistos, esperados)

        busqueda = self.listar(f"periodo={MES}&q=am-")
        self.assertEqual([i["producto"]["codigo"] for i in busqueda["items"]], ["AM-1L"])
        self.listar("periodo=2026-13", espera=400)

    def test_10_cp_03_7_duenio_y_contador_consultan_el_empleado_no(self):
        self.listar(quien=self.contador)
        self.resumen(quien=self.contador)
        self.assertEqual(self.listar(quien=self.empleada, espera=403)["code"], "SIN_PERMISO")
        self.resumen(quien=self.empleada, espera=403)

    def test_11_cp_03_7b_aislamiento_los_numeros_de_a_no_incluyen_a_b(self):
        de_b = self.crear(self.b, "FA-220", "Filtro de B", 2420, 1000)
        self.venta(de_b, 4, f"{MES}-20T12:00:00-03:00", self.b)
        self.gasto(self.b, "Gasto de B", "FIJO", 999)

        lista_a = self.listar(f"periodo={MES}&limit=100")
        self.assertNotIn(de_b, [i["producto"]["id"] for i in lista_a["items"]])
        self.assertIncluye(self.resumen(), {"unidadesVendidas": 15, "gastos": "30000.00"})
        self.assertIncluye(
            self.resumen(quien=self.b),
            {
                "unidadesVendidas": 4,
                "ventasNetas": "8000.00",
                "costoVendido": "4000.00",
                "gastos": "999.00",
            },
        )
