"""Remarcación asistida de precios en lote (HU-17)."""

import json
import time
from uuid import uuid4

from django.test import Client

from inventario import tenant
from inventario.models import Producto

from .base import Prueba, persona


class Remarcacion(Prueba):
    @classmethod
    def preparar(cls):
        cls.ana, cls.beto, cls.carla = persona("duenio-a"), persona("duenio-b"), persona("duenio-c")
        cls.free, cls.empleada, cls.contador = (
            persona("duenio-free"),
            persona("empleada"),
            persona("contador"),
        )
        cls.comercio(cls.ana, plan="PRO", EMPLEADO=cls.empleada, CONTADOR=cls.contador)
        cls.comercio(cls.beto, plan="PRO")
        cls.comercio_c = cls.comercio(cls.carla, plan="PRO")
        cls.comercio(cls.free)
        cls.usuario_a = cls.get("/me", cls.ana).json()["usuario"]["id"]
        cls.usuario_c = cls.get("/me", cls.carla).json()["usuario"]["id"]
        # A, B y C como en CP-17.1b; D sin costo cargado; X dado de baja; AJENO es de otro comercio.
        cls.prod = {
            "A": cls.crear(cls.ana, "A", 1100, 720),
            "B": cls.crear(cls.ana, "B", 2600, 1500),
            "C": cls.crear(cls.ana, "C", 1210, 700),
            "D": cls.crear(cls.ana, "D", 500, 0),
            "X": cls.crear(cls.ana, "X", 900, 400),
            "AJENO": cls.crear(cls.beto, "AJENO", 1000, 600),
        }
        cls.delete(f"/products/{cls.prod['X']}", cls.ana, espera=200)
        cls.abc = [cls.prod[c] for c in "ABC"]

    # --- Ayudas ---

    @classmethod
    def crear(cls, quien, codigo, precio, costo):
        return cls.producto(
            quien, codigo, precioVenta=precio, costoReposicion=costo, alicuotaIva=21, stockInicial=0
        )

    def vista_previa(self, datos, quien=None, espera=200):
        return self.post("/repricing/preview", quien or self.ana, datos, espera=espera).json()

    def aplicar(self, datos, quien=None, espera=201):
        return self.post("/repricing/apply", quien or self.ana, datos, espera=espera).json()

    def lotes(self, consulta="", quien=None, espera=200):
        return self.get(f"/repricing/batches{consulta}", quien or self.ana, espera=espera).json()

    def lote(self, id, quien=None, espera=200):
        return self.get(f"/repricing/batches/{id}", quien or self.ana, espera=espera).json()

    def deshacer(self, id, quien=None, espera=200):
        return self.post(f"/repricing/batches/{id}/revert", quien or self.ana, espera=espera).json()

    def precio_de(self, id, quien=None):
        return self.get(f"/products/{id}", quien or self.ana, espera=200).json()["precioVenta"]

    def historial_de(self, id, quien=None):
        ruta = f"/products/{id}/price-history"
        return self.get(ruta, quien or self.ana, espera=200).json()["items"]

    def editar_precio(self, id, precio):
        self.patch(f"/products/{id}", self.ana, {"precioVenta": precio}, espera=200)

    @staticmethod
    def item(items, codigo):
        return next(i for i in items if i["producto"]["codigo"] == codigo)

    @staticmethod
    def para_aplicar(items):
        return [
            {
                "productoId": i["producto"]["id"],
                "precioActual": i["precioActual"],
                "precioNuevo": i["precioNuevo"],
            }
            for i in items
            if i["resultado"] in ("SUBE", "BAJA")
        ]

    # --- Vista previa ---

    def test_01_cp_17_1b_porcentaje_fijo_con_redondeo_a_la_decena_sin_modificar_nada(self):
        pedido = {"criterio": "PORCENTAJE", "porcentaje": 15, "redondeo": "DECENA"}
        r = self.vista_previa({**pedido, "productoIds": self.abc})
        self.assertEqual(r["criterio"], "PORCENTAJE")
        self.assertEqual(
            r["parametros"], {"porcentaje": 15, "redondeo": "DECENA", "permitirBajas": False}
        )
        self.assertIsNone(r["motivo"])
        self.assertEqual(r["resumen"], {"suben": 3, "bajan": 0, "sinCambio": 0, "sinDatos": 0})
        self.assertIncluye(
            self.item(r["items"], "A"),
            {
                "precioActual": "1100.00",
                "precioNuevo": "1270.00",
                "variacion": "15.45",
                "margenBrutoPctActual": "20.80",
                "resultado": "SUBE",
                "estado": None,
            },
        )
        self.assertIncluye(
            self.item(r["items"], "B"), {"precioActual": "2600.00", "precioNuevo": "2990.00"}
        )
        self.assertIncluye(
            self.item(r["items"], "C"), {"precioActual": "1210.00", "precioNuevo": "1400.00"}
        )
        self.assertEqual(self.precio_de(self.prod["A"]), "1100.00")
        self.assertEqual(self.lotes()["items"], [])

    def test_02_cp_17_1c_margen_objetivo_sin_costo_cargado_no_se_puede_calcular(self):
        r = self.vista_previa({"criterio": "MARGEN_OBJETIVO", "margen": 40, "redondeo": "CENTENA"})
        self.assertIncluye(
            self.item(r["items"], "A"),
            {"precioNuevo": "1500.00", "margenBrutoPctNuevo": "41.92", "resultado": "SUBE"},
        )
        self.assertIncluye(
            self.item(r["items"], "D"),
            {
                "precioActual": "500.00",
                "precioNuevo": None,
                "variacion": None,
                "resultado": "SIN_DATOS",
            },
        )
        self.assertEqual(r["resumen"]["sinDatos"], 1)

    def test_03_sin_elegir_productos_toma_los_activos_del_comercio_y_ninguno_ajeno(self):
        r = self.vista_previa({"criterio": "PORCENTAJE", "porcentaje": 10})
        self.assertEqual([i["producto"]["codigo"] for i in r["items"]], ["A", "B", "C", "D"])
        con_ajeno = self.vista_previa(
            {
                "criterio": "PORCENTAJE",
                "porcentaje": 10,
                "productoIds": [self.prod["A"], self.prod["X"], self.prod["AJENO"]],
            }
        )
        self.assertEqual([i["producto"]["codigo"] for i in con_ajeno["items"]], ["A"])

    def test_04_cp_17_2_no_baja_precios_sin_pedirlo(self):
        # Margen objetivo 10 %: a B (costo 1500) le da 2016,67, menos que sus 2600.
        pedido = {"criterio": "MARGEN_OBJETIVO", "margen": 10, "productoIds": [self.prod["B"]]}
        sin = self.vista_previa(pedido)
        self.assertIncluye(
            self.item(sin["items"], "B"),
            {"precioNuevo": "2600.00", "variacion": "0.00", "resultado": "SIN_CAMBIO"},
        )
        con = self.vista_previa({**pedido, "permitirBajas": True})
        self.assertIncluye(
            self.item(con["items"], "B"),
            {"precioNuevo": "2016.67", "variacion": "-22.44", "resultado": "BAJA"},
        )

    def test_05_cp_17_1e_parametros_invalidos(self):
        def campos(datos):
            return list(self.vista_previa(datos, espera=400)["details"])

        self.assertEqual(campos({"criterio": "PORCENTAJE"}), ["porcentaje"])
        self.assertEqual(campos({"criterio": "PORCENTAJE", "porcentaje": 501}), ["porcentaje"])
        self.assertEqual(campos({"criterio": "MARGEN_OBJETIVO", "margen": 100}), ["margen"])
        self.assertEqual(campos({"criterio": "DESCUENTO"}), ["criterio"])
        self.assertEqual(
            campos({"criterio": "PORCENTAJE", "porcentaje": 5, "redondeo": "MIL"}), ["redondeo"]
        )
        self.assertEqual(self.vista_previa({}, espera=400)["code"], "VALIDACION")

    # --- Aplicación ---

    PARAMETROS = {"porcentaje": 15, "redondeo": "DECENA", "permitirBajas": False}

    def previa_de_15(self):
        datos = {"criterio": "PORCENTAJE", **self.PARAMETROS, "productoIds": self.abc}
        return self.vista_previa(datos)["items"]

    def test_06_cp_17_3c_datos_invalidos_nada_cambia(self):
        base = {"criterio": "PORCENTAJE", "parametros": self.PARAMETROS}
        a = {"productoId": self.prod["A"], "precioActual": "1100.00", "precioNuevo": "1270.00"}

        def detalles(items):
            return list(self.aplicar({**base, "items": items}, espera=400)["details"])

        self.assertEqual(detalles([]), ["items"])
        self.assertEqual(detalles([a, a]), ["items"])
        self.assertEqual(detalles([{**a, "precioNuevo": "0"}]), ["items.0.precioNuevo"])
        self.assertEqual(detalles([{**a, "precioNuevo": "1100"}]), ["items.0.precioNuevo"])
        baja = {"productoId": self.prod["X"], "precioActual": "900.00", "precioNuevo": "1000.00"}
        r = self.aplicar({**base, "items": [a, baja]}, espera=400)
        self.assertRegex(r["details"]["items"], "X")
        ajeno = {
            "productoId": self.prod["AJENO"],
            "precioActual": "1000.00",
            "precioNuevo": "1150.00",
        }
        r = self.aplicar({**base, "items": [a, ajeno]}, espera=404)
        self.assertEqual(r["code"], "NO_ENCONTRADO")
        self.assertEqual(self.precio_de(self.prod["A"]), "1100.00")
        self.assertEqual(self.precio_de(self.prod["AJENO"], self.beto), "1000.00")
        self.assertEqual(self.lotes()["items"], [])

    def test_07_cp_17_3b_si_un_precio_cambio_desde_la_vista_previa_no_se_aplica_nada(self):
        items = self.previa_de_15()
        self.editar_precio(self.prod["B"], 2700)
        pedido = {"criterio": "PORCENTAJE", "parametros": self.PARAMETROS}
        r = self.aplicar({**pedido, "items": self.para_aplicar(items)}, espera=409)
        self.assertEqual(r["code"], "CONFLICTO")
        self.assertEqual(
            r["details"]["productos"],
            [
                {
                    "productoId": self.prod["B"],
                    "codigo": "B",
                    "nombre": "Producto B",
                    "precioActual": "2700.00",
                }
            ],
        )
        self.assertEqual(self.precio_de(self.prod["A"]), "1100.00")
        self.assertEqual(self.precio_de(self.prod["C"]), "1210.00")
        self.assertEqual(self.lotes()["items"], [])
        self.editar_precio(self.prod["B"], 2600)

    def test_08_cp_17_3_aplicar_la_vista_previa_actualiza_precios_historial_y_lote(self):
        items = self.previa_de_15()
        pedido = {"criterio": "PORCENTAJE", "parametros": self.PARAMETROS}
        r = self.aplicar({**pedido, "items": self.para_aplicar(items)})
        type(self).lote_id = r["id"]
        self.assertIncluye(
            r,
            {
                "criterio": "PORCENTAJE",
                "parametros": self.PARAMETROS,
                "cantidad": 3,
                "usuario": {"id": self.usuario_a, "nombre": self.ana.nombre},
                "revertidoEn": None,
                "revertidos": None,
                "omitidos": None,
            },
        )
        self.assertEqual(len(r["items"]), 3)
        self.assertEqual(self.precio_de(self.prod["A"]), "1270.00")
        self.assertEqual(self.precio_de(self.prod["B"]), "2990.00")
        self.assertEqual(self.precio_de(self.prod["C"]), "1400.00")
        self.assertEqual(self.precio_de(self.prod["D"]), "500.00")
        historial = self.historial_de(self.prod["A"])
        self.assertIncluye(
            historial[0],
            {"precioVenta": "1270.00", "origen": "REMARCACION", "usuario": {"id": self.usuario_a}},
        )
        self.assertEqual(len(historial), 2)

    def test_09_el_duenio_puede_ajustar_un_precio_a_mano_antes_de_aplicar(self):
        r = self.aplicar(
            {
                "criterio": "MARGEN_OBJETIVO",
                "parametros": {"margen": 40, "redondeo": "CENTENA"},
                "items": [
                    {
                        "productoId": self.prod["D"],
                        "precioActual": "500.00",
                        "precioNuevo": "649.90",
                    }
                ],
            }
        )
        self.assertIncluye(
            r["items"][0], {"precioAnterior": "500.00", "precioNuevo": "649.90", "revertido": False}
        )
        self.assertEqual(self.precio_de(self.prod["D"]), "649.90")

    def test_10_dos_aplicaciones_simultaneas_sobre_los_mismos_productos_dejan_un_solo_lote(self):
        id = self.crear(self.ana, "SIM", 1000, 500)
        pedido = {
            "criterio": "PORCENTAJE",
            "parametros": {"porcentaje": 10},
            "items": [{"productoId": id, "precioActual": "1000.00", "precioNuevo": "1100.00"}],
        }

        def aplicar():
            r = Client(raise_request_exception=False).post(
                "/api/v1/repricing/apply",
                json.dumps(pedido),
                content_type="application/json",
                headers={"Authorization": f"Bearer {self.ana.token}"},
            )
            return r.status_code

        self.assertEqual(sorted(self.a_la_vez(aplicar, aplicar)), [201, 409])
        self.assertEqual(self.precio_de(id), "1100.00")
        self.assertEqual(len(self.historial_de(id)), 2)
        self.delete(f"/products/{id}", self.ana, espera=200)

    # --- Lotes y deshacer ---

    def test_11_cp_17_4_listado_y_detalle(self):
        lista = self.lotes()
        self.assertIsNone(lista["siguienteCursor"])
        self.assertEqual([l["cantidad"] for l in lista["items"]], [1, 1, 3])
        self.assertIncluye(
            lista["items"][2],
            {"id": self.lote_id, "criterio": "PORCENTAJE", "usuario": {"nombre": self.ana.nombre}},
        )
        detalle = self.lote(self.lote_id)
        self.assertEqual([i["producto"]["codigo"] for i in detalle["items"]], ["A", "B", "C"])
        self.assertIncluye(
            detalle["items"][0],
            {"precioAnterior": "1100.00", "precioNuevo": "1270.00", "revertido": False},
        )
        pagina = self.lotes("?limit=2")
        self.assertEqual(len(pagina["items"]), 2)
        resto = self.lotes(f"?limit=2&cursor={pagina['siguienteCursor']}")
        self.assertEqual([l["id"] for l in resto["items"]], [self.lote_id])

    def test_12_cp_17_4b_deshacer_respeta_los_precios_que_cambiaron_despues(self):
        self.editar_precio(self.prod["C"], 1450)
        r = self.deshacer(self.lote_id)
        self.assertIncluye(
            r,
            {
                "id": self.lote_id,
                "revertidos": 2,
                "omitidos": 1,
                "revertidoPor": {"id": self.usuario_a},
            },
        )
        self.assertTrue(r["revertidoEn"])
        self.assertEqual(
            r["productosOmitidos"],
            [
                {
                    "producto": {"id": self.prod["C"], "codigo": "C", "nombre": "Producto C"},
                    "precioActual": "1450.00",
                    "motivo": "El precio cambió después de la remarcación.",
                }
            ],
        )
        self.assertEqual([i["revertido"] for i in r["items"]], [True, True, False])
        self.assertEqual(self.precio_de(self.prod["A"]), "1100.00")
        self.assertEqual(self.precio_de(self.prod["B"]), "2600.00")
        self.assertEqual(self.precio_de(self.prod["C"]), "1450.00")
        historial = self.historial_de(self.prod["A"])
        self.assertEqual(
            [(h["precioVenta"], h["origen"]) for h in historial],
            [("1100.00", "REMARCACION"), ("1270.00", "REMARCACION"), ("1100.00", "ALTA")],
        )

    def test_13_cp_17_4c_no_se_deshace_dos_veces(self):
        self.assertEqual(self.deshacer(self.lote_id, espera=409)["code"], "CONFLICTO")
        self.assertEqual(self.precio_de(self.prod["A"]), "1100.00")

    def test_14_cp_15_2e_la_remarcacion_y_su_reversion_quedan_en_el_historial_de_precios(self):
        id = self.crear(self.ana, "FA-220", 1200, 700)
        pedido = {"criterio": "PORCENTAJE", "porcentaje": 15, "productoIds": [id]}
        previa = self.vista_previa(pedido)
        self.assertEqual(previa["items"][0]["precioNuevo"], "1380.00")
        aplicado = self.aplicar(
            {
                "criterio": "PORCENTAJE",
                "parametros": {"porcentaje": 15},
                "items": self.para_aplicar(previa["items"]),
            }
        )
        self.deshacer(aplicado["id"])
        historial = self.historial_de(id)
        self.assertEqual(
            [(h["precioVenta"], h["origen"], h["usuario"]["id"]) for h in historial],
            [
                ("1200.00", "REMARCACION", self.usuario_a),
                ("1380.00", "REMARCACION", self.usuario_a),
                ("1200.00", "ALTA", self.usuario_a),
            ],
        )
        self.delete(f"/products/{id}", self.ana, espera=200)

    def test_15_deshacer_omite_un_producto_dado_de_baja(self):
        id = self.crear(self.ana, "BAJA", 100, 50)
        aplicado = self.aplicar(
            {
                "criterio": "PORCENTAJE",
                "parametros": {"porcentaje": 10},
                "items": [{"productoId": id, "precioActual": "100.00", "precioNuevo": "110.00"}],
            }
        )
        self.delete(f"/products/{id}", self.ana, espera=200)
        r = self.deshacer(aplicado["id"])
        self.assertIncluye(r, {"revertidos": 0, "omitidos": 1})
        self.assertEqual(r["productosOmitidos"][0]["motivo"], "Está dado de baja.")

    # --- Plan, permisos y aislamiento ---

    PEDIDO = {"criterio": "PORCENTAJE", "porcentaje": 10}

    def test_16_cp_17_5_plan_free(self):
        r = self.vista_previa(self.PEDIDO, self.free, espera=402)
        self.assertEqual(r["code"], "PLAN_REQUERIDO")
        self.assertEqual(self.lotes("", self.free, espera=402)["code"], "PLAN_REQUERIDO")

    def test_17_cp_17_5b_el_contador_mira_y_no_opera_la_empleada_no_accede(self):
        previa = self.vista_previa({**self.PEDIDO, "productoIds": [self.prod["A"]]}, self.contador)
        self.lotes("", self.contador)
        self.lote(self.lote_id, self.contador)
        aplica = self.aplicar(
            {"criterio": "PORCENTAJE", "items": self.para_aplicar(previa["items"])},
            self.contador,
            espera=403,
        )
        self.assertEqual(aplica["code"], "SIN_PERMISO")
        r = self.deshacer(self.lote_id, self.contador, espera=403)
        self.assertEqual(r["code"], "SIN_PERMISO")
        r = self.vista_previa(self.PEDIDO, self.empleada, espera=403)
        self.assertEqual(r["code"], "SIN_PERMISO")
        self.assertEqual(self.lotes("", self.empleada, espera=403)["code"], "SIN_PERMISO")
        self.assertEqual(self.precio_de(self.prod["A"]), "1100.00")

    def test_18_cp_17_5c_un_comercio_solo_ve_y_opera_sus_lotes(self):
        de_b = self.aplicar(
            {
                "criterio": "PORCENTAJE",
                "parametros": {"porcentaje": 10},
                "items": [
                    {
                        "productoId": self.prod["AJENO"],
                        "precioActual": "1000.00",
                        "precioNuevo": "1100.00",
                    }
                ],
            },
            self.beto,
        )
        self.assertEqual(len(self.lotes("", self.beto)["items"]), 1)
        de_a = [l["id"] for l in self.lotes()["items"]]
        self.assertNotIn(de_b["id"], de_a)
        self.assertEqual(self.lote(de_b["id"], espera=404)["code"], "NO_ENCONTRADO")
        self.assertEqual(self.deshacer(de_b["id"], espera=404)["code"], "NO_ENCONTRADO")
        self.assertEqual(self.precio_de(self.prod["AJENO"], self.beto), "1100.00")
        previa = self.vista_previa(self.PEDIDO, self.beto)
        self.assertEqual([i["producto"]["codigo"] for i in previa["items"]], ["AJENO"])

    # --- Carga ---

    def test_19_carga_sintetica_remarcar_5000_productos_en_menos_de_3_s(self):
        productos = [
            Producto(
                id=uuid4(),
                comercio_id=self.comercio_c,
                codigo=f"REM-{i}",
                codigo_normalizado=f"REM-{i}",
                nombre=f"Producto de carga {i:04d}",
                precio_venta=1000 + i,
                alicuota_iva=21,
                costo_reposicion=600,
                stock_actual=10,
                stock_seguridad=1,
            )
            for i in range(5000)
        ]
        with tenant.como_sistema():
            Producto.todos.bulk_create(productos, batch_size=1000)

        previa = self.vista_previa(
            {"criterio": "PORCENTAJE", "porcentaje": 12, "redondeo": "DECENA"}, self.carla
        )
        self.assertEqual(previa["resumen"]["suben"], 5000)
        pedido = {
            "criterio": "PORCENTAJE",
            "parametros": {"porcentaje": 12, "redondeo": "DECENA"},
            "items": self.para_aplicar(previa["items"]),
        }

        inicio = time.monotonic()
        r = self.aplicar(pedido, self.carla)
        segundos = time.monotonic() - inicio
        self.assertEqual(r["cantidad"], 5000)
        self.assertEqual(self.precio_de(productos[0].id, self.carla), "1120.00")
        self.assertLess(segundos, 3)

        vuelta = self.deshacer(r["id"], self.carla)
        self.assertIncluye(vuelta, {"revertidos": 5000, "omitidos": 0})
