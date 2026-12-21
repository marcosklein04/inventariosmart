"""Catálogo de productos (HU-01)."""

import time
from decimal import Decimal

from inventario import tenant
from inventario.models import Comercio, Producto

from .base import Prueba, persona

BASE = {"precioVenta": 3900, "costoReposicion": "2340", "alicuotaIva": 21}


class Productos(Prueba):
    @classmethod
    def preparar(cls):
        cls.ana, cls.beto = persona("duenio-a"), persona("duenio-b")
        cls.empleada, cls.contador = persona("empleada"), persona("contador")
        # El comercio A en plan PRO para invitar; B queda en FREE para probar el límite.
        cls.comercio_a = cls.comercio(
            cls.ana, plan="PRO", EMPLEADO=cls.empleada, CONTADOR=cls.contador
        )
        cls.comercio_b = cls.comercio(cls.beto)
        with tenant.como_sistema():
            Comercio.objects.filter(id=cls.comercio_a).update(iva_default=Decimal("10.5"))

    def alta(self, quien, codigo, nombre, espera=201, **mas):
        datos = {**BASE, "codigo": codigo, "nombre": nombre, **mas}
        return self.post("/products", quien, datos, espera=espera).json()

    def codigos(self, consulta, quien=None):
        r = self.get(f"/products?{consulta}", quien or self.ana).json()
        return [p["codigo"] for p in r["items"]]

    def ids(self, consulta=""):
        return [p["id"] for p in self.get(f"/products?{consulta}", self.ana).json()["items"]]

    def editar(self, id, datos, quien=None, espera=200):
        return self.patch(f"/products/{id}", quien or self.ana, datos, espera=espera).json()

    def test_01_cp_01_1_el_duenio_crea_un_producto_y_aparece_en_el_listado(self):
        r = self.alta(
            self.ana, "FA-220", "Filtro Aire FA-220", stockInicial=47, stockSeguridad=10
        )
        self.assertIncluye(
            r,
            {
                "codigo": "FA-220",
                "nombre": "Filtro Aire FA-220",
                "precioVenta": "3900.00",
                "costoReposicion": "2340.00",
                "alicuotaIva": "21",
                "stockActual": 47,
                "stockSeguridad": 10,
                "estadoStock": "OK",
                "activo": True,
            },
        )
        type(self).filtro = r["id"]
        self.assertIn(self.filtro, self.ids())

    def test_02_cp_01_1b_sin_alicuota_usa_el_iva_por_defecto_del_comercio(self):
        datos = {
            "codigo": "AM-1L",
            "nombre": "Aceite Mineral 1L",
            "precioVenta": "1240",
            "costoReposicion": 880,
            "stockInicial": 8,
            "stockSeguridad": 10,
        }
        r = self.post("/products", self.ana, datos, espera=201).json()
        self.assertEqual(r["alicuotaIva"], "10.5")
        self.assertEqual(r["estadoStock"], "BAJO")
        type(self).aceite = r["id"]

    def test_03_cp_01_1c_datos_invalidos_responden_400_con_details_por_campo(self):
        r = self.alta(
            self.ana,
            "",
            "x" * 121,
            espera=400,
            precioVenta=-5,
            alicuotaIva=101,
            costoReposicion=1,
            stockInicial=-1,
        )
        self.assertEqual(r["code"], "VALIDACION")
        campos = {"codigo", "nombre", "precioVenta", "alicuotaIva", "stockInicial"}
        self.assertLessEqual(campos, set(r["details"]))

    def test_04_cp_01_2_codigo_repetido_sin_distinguir_mayusculas_responde_409(self):
        # El código se recorta y se pasa a mayúsculas antes de compararlo (RN-05).
        for codigo in ["fa-220", "  fa-220 "]:
            r = self.alta(self.ana, codigo, "Otro filtro", espera=409)
            self.assertEqual(r["code"], "CONFLICTO")
            self.assertEqual(r["details"]["productoId"], self.filtro)

    def test_05_cp_01_2c_el_mismo_codigo_puede_existir_en_otro_comercio(self):
        r = self.alta(self.beto, "FA-220", "Filtro de B")
        self.assertEqual(r["nombre"], "Filtro de B")
        nombres = [p["nombre"] for p in self.get("/products", self.ana).json()["items"]]
        self.assertNotIn("Filtro de B", nombres)

    def test_06_cp_01_3_busqueda_por_texto_y_filtros_por_estado_de_stock(self):
        bujia = self.alta(self.ana, "BI-09", "Bujía Iridium BI-09", stockInicial=0)
        type(self).bujia = bujia["id"]
        self.assertEqual(self.codigos("q=fil"), ["FA-220"])
        self.assertEqual(self.codigos("q=bi-"), ["BI-09"])
        self.assertEqual(self.codigos("estado=BAJO"), ["AM-1L"])
        self.assertEqual(self.codigos("estado=SIN_STOCK"), ["BI-09"])
        self.assertEqual(self.codigos("estado=OK"), ["FA-220"])

    def test_07_cp_01_3b_la_paginacion_por_cursor_recorre_todo_en_orden_sin_repetir(self):
        for nombre in ["Correa CD-44", "Pastilla PF-11"]:
            self.alta(self.ana, nombre.split()[1], nombre)
        vistos, cursor = [], None
        for _ in range(10):
            sufijo = f"&cursor={cursor}" if cursor else ""
            r = self.get(f"/products?limit=2{sufijo}", self.ana).json()
            self.assertLessEqual(len(r["items"]), 2)
            vistos += [p["nombre"] for p in r["items"]]
            cursor = r["siguienteCursor"]
            if not cursor:
                break
        self.assertEqual(vistos, sorted(vistos))
        self.assertEqual(len(set(vistos)), 5)
        self.assertIsNone(cursor)

        r = self.get("/products?cursor=zzz", self.ana, espera=400).json()
        self.assertEqual(r["code"], "VALIDACION")

    def test_08_cp_01_3c_la_empleada_consulta_sin_costo_reposicion(self):
        lista = self.get("/products", self.empleada).json()["items"]
        self.assertTrue(lista)
        for p in lista:
            self.assertNotIn("costoReposicion", p)
            self.assertIn("precioVenta", p)
            self.assertIn("stockActual", p)
        uno = self.get(f"/products/{self.filtro}", self.empleada).json()
        self.assertNotIn("costoReposicion", uno)
        duenio = self.get(f"/products/{self.filtro}", self.ana).json()
        self.assertEqual(duenio["costoReposicion"], "2340.00")

    def test_09_cp_01_3d_el_contador_no_accede_al_catalogo(self):
        r = self.get("/products", self.contador, espera=403).json()
        self.assertEqual(r["code"], "SIN_PERMISO")

    def test_10_cp_01_4e_dias_de_anticipacion_de_la_alerta_default_3_editable_0_a_90(self):
        inicial = self.get(f"/products/{self.filtro}", self.ana).json()
        self.assertEqual(inicial["diasAnticipacionAlerta"], 3)
        self.assertEqual(
            self.editar(self.filtro, {"diasAnticipacionAlerta": 10})["diasAnticipacionAlerta"], 10
        )
        r = self.editar(self.filtro, {"diasAnticipacionAlerta": 120}, espera=400)
        self.assertEqual(r["code"], "VALIDACION")
        self.assertIn("diasAnticipacionAlerta", r["details"])
        self.editar(self.filtro, {"diasAnticipacionAlerta": -1}, espera=400)
        alta = self.alta(self.ana, "ANT-5", "Con anticipación", diasAnticipacionAlerta=5)
        self.assertEqual(alta["diasAnticipacionAlerta"], 5)

    def test_11_cp_01_4c_la_empleada_no_crea_edita_ni_da_de_baja(self):
        self.alta(self.empleada, "X", "Xx", espera=403)
        self.editar(self.filtro, {"nombre": "Hack"}, self.empleada, espera=403)
        self.delete(f"/products/{self.filtro}", self.empleada, espera=403)

    def test_12_cp_01_4_la_edicion_se_refleja_de_inmediato_y_recalcula_el_estado(self):
        r = self.editar(
            self.filtro, {"precioVenta": "3990", "stockSeguridad": 50, "categoria": "Filtros"}
        )
        self.assertIncluye(
            r,
            {
                "precioVenta": "3990.00",
                "stockSeguridad": 50,
                "estadoStock": "BAJO",
                "categoria": "Filtros",
            },
        )
        r = self.get(f"/products/{self.filtro}", self.ana).json()
        self.assertEqual(r["precioVenta"], "3990.00")

    def test_13_cp_01_4b_el_stock_actual_no_se_edita_a_mano(self):
        r = self.editar(self.filtro, {"stockActual": 100}, espera=400)
        self.assertEqual(r["code"], "VALIDACION")
        self.assertRegex(r["details"]["stockActual"], "movimiento")
        self.assertEqual(self.get(f"/products/{self.filtro}", self.ana).json()["stockActual"], 47)

    def test_14_cp_01_4_cambiar_el_codigo_a_uno_existente_responde_409(self):
        self.editar(self.aceite, {"codigo": "fa-220"}, espera=409)

    def test_15_cp_01_5_la_baja_es_logica_desaparece_del_listado_y_sigue_por_id(self):
        r = self.delete(f"/products/{self.bujia}", self.ana, espera=200).json()
        self.assertIs(r["activo"], False)
        self.assertNotIn(self.bujia, self.ids())
        self.assertEqual(self.ids("activo=false"), [self.bujia])
        self.get(f"/products/{self.bujia}", self.ana, espera=200)

    def test_16_cp_01_2b_crear_con_el_codigo_de_un_producto_dado_de_baja_sugiere_reactivar(self):
        r = self.alta(self.ana, "BI-09", "Bujía nueva", espera=409)
        self.assertRegex(r["message"], "[Rr]eactiv")
        self.assertIs(r["details"]["activo"], False)

    def test_17_cp_01_5b_reactivacion(self):
        r = self.editar(self.bujia, {"activo": True})
        self.assertIncluye(r, {"activo": True, "codigo": "BI-09"})
        self.assertIn(self.bujia, self.ids())

    def test_18_cp_01_7_acceso_cruzado_responde_404_y_no_modifica(self):
        self.get(f"/products/{self.filtro}", self.beto, espera=404)
        self.editar(self.filtro, {"nombre": "Hack"}, self.beto, espera=404)
        self.delete(f"/products/{self.filtro}", self.beto, espera=404)
        r = self.get(f"/products/{self.filtro}", self.ana).json()
        self.assertIncluye(r, {"nombre": "Filtro Aire FA-220", "activo": True})

    def test_19_cp_01_6_el_plan_free_se_frena_en_50_productos_activos_pro_no_cp_01_6b(self):
        # B tiene 1 producto (FA-220). Cargamos 49 más en lote como sistema.
        with tenant.como_sistema():
            Producto.todos.bulk_create(
                Producto(
                    comercio_id=self.comercio_b,
                    codigo=f"LOTE-{i}",
                    codigo_normalizado=f"LOTE-{i}",
                    nombre=f"Producto en lote {i:02d}",
                    precio_venta=100,
                    alicuota_iva=21,
                    costo_reposicion=60,
                    stock_actual=1,
                )
                for i in range(49)
            )
        r = self.alta(self.beto, "N51", "Número 51", espera=402)
        self.assertIncluye(r, {"code": "PLAN_REQUERIDO", "details": {"planMinimo": "PRO"}})

        with tenant.como_sistema():
            lote = Producto.todos.get(comercio_id=self.comercio_b, codigo_normalizado="LOTE-0")
            Producto.todos.filter(id=lote.id).update(activo=False)
        self.alta(self.beto, "N51", "Número 51")
        self.editar(lote.id, {"activo": True}, self.beto, espera=402)

        with tenant.como_sistema():
            Comercio.objects.filter(id=self.comercio_b).update(plan="PRO")
        self.editar(lote.id, {"activo": True}, self.beto)
        self.alta(self.beto, "N52", "Número 52")

    def test_20_rendimiento_300_productos_y_busqueda_por_texto_rapida(self):
        with tenant.como_sistema():
            Producto.todos.bulk_create(
                Producto(
                    comercio_id=self.comercio_a,
                    codigo=f"PERF-{i}",
                    codigo_normalizado=f"PERF-{i}",
                    nombre=f"Artículo de prueba {i:03d}",
                    precio_venta=10 + i,
                    alicuota_iva=21,
                    costo_reposicion=5 + i,
                    stock_actual=i % 7,
                    stock_seguridad=3,
                )
                for i in range(300)
            )
        consulta = "/products?q=prueba%2029&limit=50"
        self.get(consulta, self.ana)  # calienta la conexión y la caché; se mide la segunda
        inicio = time.monotonic()
        r = self.get(consulta, self.ana).json()
        ms = (time.monotonic() - inicio) * 1000
        self.assertGreaterEqual(len(r["items"]), 10)
        self.assertLess(ms, 500, "RNF-04")
