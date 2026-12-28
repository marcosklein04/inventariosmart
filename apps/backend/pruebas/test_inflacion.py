"""Precios frente a la inflación (HU-15), remarcación con los precios sugeridos (HU-17) y las
consultas del asistente que dependen del IPC (HU-08)."""

import copy
import json
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest import mock
from urllib.parse import urlencode
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test.client import MULTIPART_CONTENT, encode_multipart

from inventario import tenant
from inventario.api import iso
from inventario.campos import ahora
from inventario.indicadores import fuentes
from inventario.models import (
    Comercio,
    IndicadorActualizacion,
    IndicadorEconomico,
    Movimiento,
    PrecioProveedor,
    PrecioVentaHistorial,
    Producto,
)

from .base import Prueba, persona

HORA = timedelta(hours=1)


def lectura(serie, fecha, valor):
    return serie, date.fromisoformat(fecha), Decimal(valor)


# IPC general de cada mes: 10.000 en enero de 2026, 12.000 en junio (+20 %) y el dato real de
# agosto.
IPC = {
    "2025-09": "8400",
    "2025-10": "8800",
    "2025-11": "9200",
    "2025-12": "9600",
    "2026-01": "10000",
    "2026-02": "10400",
    "2026-03": "10800",
    "2026-04": "11200",
    "2026-05": "11600",
    "2026-06": "12000",
    "2026-07": "12100",
    "2026-08": "12276.766",
}

LECTURAS = [
    lectura(serie, f"{mes}-01", valor)
    for mes, general in IPC.items()
    for serie, valor in (
        ("IPC_GENERAL", general),
        # Bienes sube 19 % entre enero y junio.
        ("IPC_BIENES", "11900" if mes == "2026-06" else general),
    )
] + [
    lectura("INFLACION_MENSUAL", "2026-07-31", "2.1"),
    lectura("INFLACION_MENSUAL", "2026-08-31", "1.7"),
    lectura("INFLACION_INTERANUAL", "2026-08-31", "33.5"),
    lectura("USD_MINORISTA", "2026-09-24", "1538.39"),
    lectura("USD_MINORISTA", "2026-09-25", "1545.12"),
]


class FuenteFalsa:
    """Fuente de indicadores simulada: cuenta las llamadas y puede caerse."""

    def __init__(self):
        self.lecturas, self.llamadas, self.fallar = [], 0, False

    def __call__(self, desde):
        self.llamadas += 1
        if self.fallar:
            raise fuentes.ErrorFuente("respondió 500")
        return [x for x in self.lecturas if x[1] >= desde]


def respuesta_del_modelo(*bloques, parar="end_turn"):
    uso = {"input_tokens": 100, "output_tokens": 20}
    modelo = "modelo-de-prueba"
    return {"content": list(bloques), "stop_reason": parar, "usage": uso, "model": modelo}


def pedido_del_modelo(id, nombre, entrada):
    return {"type": "tool_use", "id": id, "name": nombre, "input": entrada}


class Inflacion(Prueba):
    @classmethod
    def preparar(cls):
        cls.fuente = FuenteFalsa()
        parche = mock.patch.dict(fuentes.FUENTES, {"PRUEBA": cls.fuente}, clear=True)
        parche.start()
        cls.addClassCleanup(parche.stop)
        cls.addClassCleanup(cls.vaciar_indicadores)
        cls.vaciar_indicadores()

        cls.ana, cls.beto, cls.carla = persona("duenio-a"), persona("duenio-b"), persona("duenio-c")
        cls.free, cls.empleada, cls.contador = (
            persona("duenio-free"),
            persona("empleada"),
            persona("contador"),
        )
        cls.cuentas = {"a": cls.ana, "b": cls.beto, "c": cls.carla, "f": cls.free}
        cls.comercios, cls.usuarios, cls.prod = {}, {}, {}
        cls.comercio(cls.ana, plan="PRO", EMPLEADO=cls.empleada, CONTADOR=cls.contador)
        cls.comercio(cls.beto, plan="PRO")
        cls.comercio(cls.carla, plan="PRO")
        cls.comercio(cls.free)
        for clave, quien in cls.cuentas.items():
            me = cls.get("/me", quien).json()
            cls.comercios[clave], cls.usuarios[clave] = me["comercio"]["id"], me["usuario"]["id"]

        # CP-15.3: A (1000 → 1100, costo 600 → 720, 30 unidades) y B (2000 → 2600, costo
        # 1200 → 1500, 10 unidades) entre enero y junio de 2026. C no tiene ventas ni historial de
        # costos (CP-15.4b).
        proveedor = cls.post(
            "/suppliers", cls.ana, {"nombre": "Distribuidora Norte", "leadTimeDias": 5}, espera=201
        ).json()["id"]
        canasta = [
            ("A", (1000, 1100), (600, 720), 30, "03-15"),
            ("B", (2000, 2600), (1200, 1500), 10, "04-15"),
        ]
        for codigo, precios, costos, unidades, fecha in canasta:
            id = cls.crear(cls.ana, codigo, precios[1], costos[1], stockInicial=100)
            cls.prod[codigo] = id
            cls.patch(f"/products/{id}", cls.ana, {"proveedorPrincipalId": proveedor}, espera=200)
            cls.fechar(
                "a",
                id,
                [("2026-01-10T15:00:00Z", precios[0]), ("2026-06-10T15:00:00Z", precios[1])],
                [("2026-01-10T15:00:00Z", costos[0]), ("2026-06-10T15:00:00Z", costos[1])],
                proveedor,
            )
            cls.vender(id, unidades, f"2026-{fecha}T15:00:00Z")
        cls.prod["C"] = cls.crear(cls.ana, "C", 1210, 700)
        precios_c = [("2026-01-10T15:00:00Z", 1000), ("2026-05-20T15:00:00Z", 1210)]
        cls.fechar("a", cls.prod["C"], precios_c)

    # --- Ayudas ---

    @classmethod
    def vaciar_indicadores(cls):
        IndicadorEconomico.objects.using("duenio").all().delete()
        IndicadorActualizacion.objects.using("duenio").all().delete()

    @classmethod
    def crear(cls, quien, codigo, precio, costo, **mas):
        mas = {"alicuotaIva": 21, "stockInicial": 0, **mas}
        return cls.producto(quien, codigo, precioVenta=precio, costoReposicion=costo, **mas)

    @classmethod
    def vender(cls, producto, cantidad, fecha, quien=None):
        datos = {"tipo": "VENTA", "productoId": producto, "cantidad": cantidad, "fecha": fecha}
        return cls.post("/movements", quien or cls.ana, datos, espera=201)

    @classmethod
    def fechar(cls, clave, producto, precios, costos=(), proveedor=None):
        """Precios y costos con fecha pasada: el historial es de sólo inserción para la API."""
        datos = {"comercio_id": cls.comercios[clave], "usuario_id": cls.usuarios[clave]}
        PrecioVentaHistorial.todos.using("duenio").bulk_create(
            PrecioVentaHistorial(
                **datos,
                producto_id=producto,
                precio_venta=precio,
                alicuota_iva=21,
                vigente_desde=datetime.fromisoformat(fecha),
                origen="EDICION",
            )
            for fecha, precio in precios
        )
        PrecioProveedor.todos.using("duenio").bulk_create(
            PrecioProveedor(
                **datos,
                producto_id=producto,
                proveedor_id=proveedor,
                costo_neto=costo,
                vigente_desde=datetime.fromisoformat(fecha),
                origen="MANUAL",
            )
            for fecha, costo in costos
        )

    @staticmethod
    def fijar_estado(actualizado_en=None):
        """Estado de la última consulta a la fuente; sin fecha, nunca se consultó."""
        IndicadorActualizacion.objects.using("duenio").all().delete()
        if actualizado_en:
            IndicadorActualizacion.objects.using("duenio").create(
                fuente="PRUEBA", actualizado_en=actualizado_en, intentado_en=actualizado_en
            )

    def indicadores(self, quien=None, **opciones):
        return self.get("/indicators", quien or self.ana, **opciones)

    def comparacion(self, consulta="", quien=None, **opciones):
        r = self.get(f"/insights/inflation{consulta}", quien or self.ana, **opciones)
        return r.json()

    def historial(self, producto, quien=None, consulta="", **opciones):
        ruta = f"/products/{producto}/price-history{consulta}"
        return self.get(ruta, quien or self.beto, **opciones).json()

    def precio_de(self, producto, quien=None):
        r = self.get(f"/products/{producto}", quien or self.ana, espera=200)
        return r.json()["precioVenta"]

    # --- Indicadores económicos oficiales ---

    def test_01_cp_15_1c_sin_datos_y_con_la_fuente_caida_responde_200_con_todo_vacio(self):
        self.fuente.fallar = True
        self.assertEqual(
            self.indicadores(espera=200).json(),
            {
                "inflacionMensual": None,
                "inflacionInteranual": None,
                "dolarMinorista": None,
                "ipc": None,
                "actualizadoEn": None,
                "desactualizado": True,
            },
        )

    def test_02_tras_una_falla_no_insiste_con_la_fuente_en_cada_pedido(self):
        antes = self.fuente.llamadas
        self.indicadores(espera=200)
        self.assertEqual(self.fuente.llamadas, antes)

    def test_03_cp_15_1_indicadores_vigentes_con_su_fecha_y_su_fuente(self):
        self.fuente.fallar = False
        self.fuente.lecturas = LECTURAS
        self.fijar_estado()
        antes = self.fuente.llamadas
        r = self.indicadores(espera=200).json()
        self.assertEqual(self.fuente.llamadas, antes + 1)
        self.assertIncluye(
            r,
            {
                "inflacionMensual": {"valor": "1.70", "fecha": "2026-08-31", "fuente": "BCRA"},
                "inflacionInteranual": {"valor": "33.50", "fecha": "2026-08-31", "fuente": "BCRA"},
                "dolarMinorista": {"valor": "1545.12", "fecha": "2026-09-25", "fuente": "BCRA"},
                "ipc": {"valor": "12276.77", "periodo": "2026-08", "fuente": "INDEC"},
                "desactualizado": False,
            },
        )
        actualizado = datetime.fromisoformat(r["actualizadoEn"])
        self.assertLess(abs(ahora() - actualizado), timedelta(minutes=5))

    def test_04_cp_15_1d_con_datos_vigentes_no_consulta_la_fuente_en_cada_pedido(self):
        self.fijar_estado(ahora() - HORA)
        antes = self.fuente.llamadas
        self.indicadores(espera=200)
        self.indicadores(espera=200)
        self.assertEqual(self.fuente.llamadas, antes)

    def test_05_cp_15_1b_con_la_fuente_caida_sirve_el_ultimo_dato_como_desactualizado(self):
        ayer = ahora() - 25 * HORA
        self.fijar_estado(ayer)
        self.fuente.fallar = True
        antes = self.fuente.llamadas
        r = self.indicadores(espera=200).json()
        self.assertEqual(self.fuente.llamadas, antes + 1)
        self.assertIncluye(
            r,
            {
                "inflacionMensual": {"valor": "1.70", "fecha": "2026-08-31"},
                "dolarMinorista": {"valor": "1545.12"},
                "ipc": {"periodo": "2026-08"},
                "actualizadoEn": iso(ayer),
                "desactualizado": True,
            },
        )
        self.fuente.fallar = False
        self.fijar_estado(ahora())

    def test_06_una_nueva_lectura_corrige_el_valor_guardado_sin_duplicar_la_fecha(self):
        self.fuente.lecturas = [*LECTURAS, lectura("USD_MINORISTA", "2026-09-25", "1546")]
        self.fijar_estado(ahora() - 25 * HORA)
        r = self.indicadores(espera=200).json()
        self.assertIncluye(r["dolarMinorista"], {"valor": "1546.00", "fecha": "2026-09-25"})
        filas = IndicadorEconomico.objects.using("duenio").filter(
            serie="USD_MINORISTA", fecha=date(2026, 9, 25)
        )
        self.assertEqual(filas.count(), 1)
        self.fuente.lecturas = LECTURAS
        self.fijar_estado(ahora() - 25 * HORA)
        self.indicadores(espera=200)

    # --- Historial de precios de venta ---

    def test_07_cp_15_2_el_alta_y_la_edicion_dejan_historial(self):
        id = self.prod["FA-220"] = self.crear(self.beto, "FA-220", 1000, 600, stockInicial=20)
        self.patch(f"/products/{id}", self.beto, {"precioVenta": 1100}, espera=200)
        r = self.historial(id)
        self.assertIsNone(r["siguienteCursor"])
        self.assertEqual(len(r["items"]), 2)
        self.assertIncluye(
            r["items"][0],
            {
                "precioVenta": "1100.00",
                "alicuotaIva": "21",
                "origen": "EDICION",
                "usuario": {"id": self.usuarios["b"], "nombre": self.beto.nombre},
            },
        )
        self.assertIncluye(r["items"][1], {"precioVenta": "1000.00", "origen": "ALTA"})
        self.assertGreater(
            datetime.fromisoformat(r["items"][0]["vigenteDesde"]),
            datetime.fromisoformat(r["items"][1]["vigenteDesde"]),
        )

    def test_08_cp_15_2b_sin_cambio_de_precio_no_hay_fila_nueva(self):
        id = self.prod["FA-220"]
        cambios = [
            {"nombre": "Filtro de aire FA-220"},
            {"precioVenta": 1100},
            {"stockSeguridad": 3},
        ]
        for cambio in cambios:
            self.patch(f"/products/{id}", self.beto, cambio, espera=200)
        self.assertEqual(len(self.historial(id)["items"]), 2)

    def test_09_cambiar_solo_la_alicuota_de_iva_tambien_queda_registrado(self):
        id = self.crear(self.beto, "IVA-1", 500, 300)
        self.patch(f"/products/{id}", self.beto, {"alicuotaIva": 10.5}, espera=200)
        r = self.historial(id)
        self.assertEqual([i["alicuotaIva"] for i in r["items"]], ["10.5", "21"])
        self.delete(f"/products/{id}", self.beto, espera=200)

    def test_10_cp_15_2c_la_importacion_tambien_registra(self):
        planilla = (
            "codigo;nombre;precio;costo;stock;iva\n"
            "FA-220;Filtro de aire FA-220;1200;600;0;21\n"
            "AM-1L;Aceite Mineral 1L;500;300;5;21\n"
        )
        cuerpo = encode_multipart(
            "BoUnDaRyStRiNg", {"archivo": SimpleUploadedFile("productos.csv", planilla.encode())}
        )
        previa = self.post(
            "/import/preview", self.beto, cuerpo, content_type=MULTIPART_CONTENT, espera=200
        ).json()

        def importar():
            return self.post("/import/commit", self.beto, {"filas": previa["filas"]}, espera=201)

        self.assertIncluye(importar().json(), {"creados": 1, "actualizados": 1})
        filtro = self.historial(self.prod["FA-220"])
        self.assertEqual(len(filtro["items"]), 3)
        self.assertIncluye(filtro["items"][0], {"precioVenta": "1200.00", "origen": "IMPORT"})
        lista = self.get("/products?q=AM-1L", self.beto).json()
        self.prod["AM-1L"] = lista["items"][0]["id"]
        aceite = self.historial(self.prod["AM-1L"])
        self.assertEqual(len(aceite["items"]), 1)
        self.assertIncluye(
            aceite["items"][0],
            {"precioVenta": "500.00", "origen": "IMPORT", "usuario": {"id": self.usuarios["b"]}},
        )

        # Reimportar la misma planilla no cambia precios: el historial queda igual.
        self.assertIncluye(importar().json(), {"creados": 0, "actualizados": 2})
        self.assertEqual(len(self.historial(self.prod["FA-220"])["items"]), 3)
        self.assertEqual(len(self.historial(self.prod["AM-1L"])["items"]), 1)

    def test_11_el_historial_se_pagina_por_cursor(self):
        id = self.prod["FA-220"]
        primera = self.historial(id, consulta="?limit=2")
        self.assertEqual(len(primera["items"]), 2)
        self.assertIsInstance(primera["siguienteCursor"], str)
        consulta = "?" + urlencode({"limit": 2, "cursor": primera["siguienteCursor"]})
        segunda = self.historial(id, consulta=consulta)
        self.assertEqual([i["precioVenta"] for i in segunda["items"]], ["1000.00"])
        self.assertIsNone(segunda["siguienteCursor"])

    # --- Comparación contra la inflación ---

    def test_12_cp_15_3_indices_base_100_variaciones_y_brechas(self):
        r = self.comparacion("?desde=2026-01&hasta=2026-06")
        self.assertIncluye(
            r,
            {
                "desde": "2026-01",
                "hasta": "2026-06",
                "recortado": False,
                "meses": ["2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06"],
                "variaciones": {
                    "misPrecios": "18.00",
                    "misCostos": "22.00",
                    "ipc": "20.00",
                    "ipcBienes": "19.00",
                },
                "brechas": {"preciosVsIpc": "-1.67", "preciosVsCostos": "-3.28"},
                "motivo": None,
            },
        )
        self.assertEqual(
            r["series"]["misPrecios"], ["100.00", "100.00", "100.00", "100.00", "100.00", "118.00"]
        )
        self.assertEqual(r["series"]["misCostos"][5], "122.00")
        self.assertEqual(
            r["series"]["ipc"], ["100.00", "104.00", "108.00", "112.00", "116.00", "120.00"]
        )
        self.assertEqual(r["series"]["ipcBienes"][5], "119.00")

    def test_13_cp_15_4_atrasado_adelantado_y_precios_sugeridos_sin_cambiar_ningun_precio(self):
        r = self.comparacion("?desde=2026-01&hasta=2026-06")
        self.assertEqual([p["producto"]["codigo"] for p in r["productos"]], ["A", "C", "B"])
        self.assertIncluye(
            r["productos"][0],
            {
                "producto": {"id": self.prod["A"], "codigo": "A"},
                "unidadesVendidas": 30,
                "precioInicial": "1000.00",
                "precioFinal": "1100.00",
                "costoInicial": "600.00",
                "costoFinal": "720.00",
                "variacionPrecio": "10.00",
                "variacionCosto": "20.00",
                "variacionReal": "-8.33",
                "estado": "ATRASADO",
                "precioSugeridoInflacion": "1200.00",
                "precioSugeridoMargen": "1200.00",
                "datosDesde": "2026-01-10T15:00:00.000Z",
            },
        )
        self.assertIncluye(
            r["productos"][2],
            {
                "unidadesVendidas": 10,
                "variacionPrecio": "30.00",
                "variacionCosto": "25.00",
                "variacionReal": "8.33",
                "estado": "ADELANTADO",
                "precioSugeridoInflacion": "2400.00",
                "precioSugeridoMargen": "2500.00",
            },
        )
        self.assertEqual(self.precio_de(self.prod["A"]), "1100.00")

    def test_14_cp_15_4b_alineado_y_sin_historial_de_costos(self):
        r = self.comparacion("?desde=2026-01&hasta=2026-06")
        self.assertIncluye(
            r["productos"][1],
            {
                "producto": {"codigo": "C"},
                "unidadesVendidas": 0,
                "precioInicial": "1000.00",
                "precioFinal": "1210.00",
                "costoInicial": "700.00",
                "costoFinal": "700.00",
                "variacionReal": "0.83",
                "estado": "ALINEADO",
                "variacionCosto": "0.00",
                "precioSugeridoMargen": "1000.00",
            },
        )

    def test_15_una_venta_anulada_no_cuenta_en_la_canasta(self):
        extra = self.vender(self.prod["B"], 5, "2026-05-10T15:00:00Z").json()["id"]
        con_extra = self.comparacion("?desde=2026-01&hasta=2026-06")
        self.assertEqual(con_extra["productos"][2]["unidadesVendidas"], 15)
        self.post(f"/movements/{extra}/anular", self.ana, {})
        r = self.comparacion("?desde=2026-01&hasta=2026-06")
        self.assertEqual(r["variaciones"]["misPrecios"], "18.00")
        self.assertEqual(r["productos"][2]["unidadesVendidas"], 10)

    def test_16_por_defecto_cubre_los_ultimos_seis_meses_hasta_el_ultimo_ipc_publicado(self):
        r = self.comparacion()
        self.assertIncluye(r, {"desde": "2026-03", "hasta": "2026-08", "recortado": False})
        self.assertEqual(len(r["meses"]), 6)
        self.assertEqual(r["series"]["ipc"][5], "113.67")

    def test_16b_el_ultimo_mes_sale_de_la_inflacion_del_bcra_si_falta_el_indice(self):
        septiembre = IndicadorEconomico.objects.using("duenio").create(
            serie="INFLACION_MENSUAL", fecha=date(2026, 9, 30), valor=Decimal("1.5"), fuente="BCRA"
        )
        self.addCleanup(septiembre.delete, using="duenio")
        self.assertIncluye(
            self.indicadores(espera=200).json(),
            {"ipc": {"valor": "12460.92", "periodo": "2026-09", "fuente": "INDEC"}},
        )
        r = self.comparacion("?desde=2026-04")
        self.assertIncluye(r, {"desde": "2026-04", "hasta": "2026-09"})
        self.assertEqual(r["series"]["ipc"][5], "111.26")
        # Bienes no tiene equivalente en el BCRA: queda sin dato ese mes.
        self.assertIsNone(r["series"]["ipcBienes"][5])

    def test_17_cp_15_3b_recorta_el_periodo_al_ultimo_mes_con_ipc_publicado(self):
        r = self.comparacion("?desde=2026-04&hasta=2026-09")
        self.assertIncluye(r, {"desde": "2026-04", "hasta": "2026-08", "recortado": True})
        self.assertEqual(r["meses"], ["2026-04", "2026-05", "2026-06", "2026-07", "2026-08"])
        futuro = self.comparacion("?desde=2026-09&hasta=2026-10")
        self.assertIncluye(futuro, {"desde": "2026-08", "hasta": "2026-08", "recortado": True})

    def test_18_cp_15_3c_sin_ventas_en_el_periodo(self):
        # El comercio B vendió recién en julio: entre enero y junio no tiene ventas.
        self.vender(self.prod["FA-220"], 2, "2026-07-10T15:00:00Z", self.beto)
        r = self.comparacion("?desde=2026-01&hasta=2026-06", self.beto)
        self.assertEqual(r["motivo"], "SIN_VENTAS")
        self.assertEqual(r["series"]["misPrecios"], [])
        self.assertEqual(r["series"]["misCostos"], [])
        self.assertEqual(len(r["series"]["ipc"]), 6)
        self.assertEqual(r["series"]["ipc"][5], "120.00")
        variaciones = {"misPrecios": None, "misCostos": None, "ipc": "20.00"}
        self.assertIncluye(r["variaciones"], variaciones)
        self.assertEqual(r["brechas"], {"preciosVsIpc": None, "preciosVsCostos": None})
        self.assertGreater(len(r["productos"]), 0)

    def test_19_cp_15_3d_periodo_invalido(self):
        invertido = self.comparacion("?desde=2026-07&hasta=2026-06", espera=400)
        self.assertEqual(invertido["code"], "VALIDACION")
        self.assertIn("desde", invertido["details"])
        largo = self.comparacion("?desde=2024-08&hasta=2026-08", espera=400)
        self.assertIn("hasta", largo["details"])
        formato = self.comparacion("?desde=2026-1", espera=400)
        self.assertIn("desde", formato["details"])
        sin_tope = self.comparacion("?desde=2020-01", espera=400)
        self.assertEqual(sin_tope["code"], "VALIDACION")

    # --- Plan, permisos y aislamiento ---

    def test_20_cp_15_5_el_plan_free_ve_los_indicadores_pero_no_la_comparacion(self):
        r = self.comparacion("", self.free, espera=402)
        self.assertIncluye(r, {"code": "PLAN_REQUERIDO", "details": {"planMinimo": "PRO"}})
        self.indicadores(self.free, espera=200)
        id = self.crear(self.free, "FREE-1", 100, 50)
        self.assertEqual(self.historial(id, self.free, espera=402)["code"], "PLAN_REQUERIDO")

    def test_21_cp_15_5b_el_contador_consulta_y_la_empleada_no(self):
        self.comparacion("?desde=2026-01&hasta=2026-06", self.contador)
        self.indicadores(self.contador, espera=200)
        self.historial(self.prod["A"], self.contador)
        self.assertEqual(self.comparacion("", self.empleada, espera=403)["code"], "SIN_PERMISO")
        r = self.historial(self.prod["A"], self.empleada, espera=403)
        self.assertEqual(r["code"], "SIN_PERMISO")
        self.indicadores(self.empleada, espera=200)

    def test_22_sin_sesion_no_se_ven_los_indicadores(self):
        r = self.pedir("GET", "/indicators", espera=401).json()
        self.assertEqual(r["code"], "NO_AUTENTICADO")

    def test_23_cp_15_5c_un_comercio_solo_ve_sus_productos_y_su_historial(self):
        consulta = "?desde=2026-01&hasta=2026-08"
        def codigos(quien=None):
            r = self.comparacion(consulta, quien)
            return sorted(p["producto"]["codigo"] for p in r["productos"])

        self.assertEqual(codigos(), ["A", "B", "C"])
        self.assertEqual(codigos(self.beto), ["AM-1L", "FA-220"])
        ajeno = self.historial(self.prod["FA-220"], self.ana, espera=404)
        self.assertEqual(ajeno["code"], "NO_ENCONTRADO")

    # --- HU-17: remarcación con los precios sugeridos (el IPC es global y vive en esta suite) ---

    PERIODO = {"desde": "2026-01", "hasta": "2026-06"}

    def vista_previa(self, datos, quien=None, espera=200):
        return self.post("/repricing/preview", quien or self.ana, datos, espera=espera).json()

    @staticmethod
    def item(items, codigo):
        return next(i for i in items if i["producto"]["codigo"] == codigo)

    def test_24_cp_17_1_alcanzar_la_inflacion_sin_modificar_nada(self):
        r = self.vista_previa({"criterio": "INFLACION", **self.PERIODO})
        self.assertIsNone(r["motivo"])
        self.assertIncluye(r["parametros"], self.PERIODO)
        self.assertEqual(r["resumen"], {"suben": 1, "bajan": 0, "sinCambio": 2, "sinDatos": 0})
        self.assertIncluye(
            self.item(r["items"], "A"),
            {
                "precioActual": "1100.00",
                "precioNuevo": "1200.00",
                "variacion": "9.09",
                "margenBrutoPctActual": "20.80",
                "margenBrutoPctNuevo": "27.40",
                "resultado": "SUBE",
                "estado": "ATRASADO",
            },
        )
        self.assertIncluye(
            self.item(r["items"], "B"),
            {
                "precioActual": "2600.00",
                "precioNuevo": "2600.00",
                "resultado": "SIN_CAMBIO",
                "estado": "ADELANTADO",
            },
        )
        self.assertIncluye(
            self.item(r["items"], "C"),
            {"precioNuevo": "1210.00", "resultado": "SIN_CAMBIO", "estado": "ALINEADO"},
        )
        self.assertEqual(self.precio_de(self.prod["A"]), "1100.00")

    def test_25_cp_17_2_baja_precios_solo_si_se_pide(self):
        r = self.vista_previa({"criterio": "INFLACION", **self.PERIODO, "permitirBajas": True})
        self.assertIncluye(
            self.item(r["items"], "B"),
            {"precioNuevo": "2400.00", "variacion": "-7.69", "resultado": "BAJA"},
        )
        self.assertEqual(r["resumen"], {"suben": 1, "bajan": 2, "sinCambio": 0, "sinDatos": 0})

    def test_26_cp_17_1d_elegir_los_productos_por_su_estado_frente_a_la_inflacion(self):
        pedido = {"criterio": "INFLACION", **self.PERIODO, "estado": "ATRASADO"}
        atrasados = self.vista_previa(pedido)
        self.assertEqual([i["producto"]["codigo"] for i in atrasados["items"]], ["A"])
        # El estado también sirve con los criterios que no usan la inflación.
        con_porcentaje = self.vista_previa(
            {"criterio": "PORCENTAJE", "porcentaje": 10, **self.PERIODO, "estado": "ADELANTADO"}
        )
        self.assertEqual(len(con_porcentaje["items"]), 1)
        b = self.item(con_porcentaje["items"], "B")
        self.assertIncluye(b, {"precioNuevo": "2860.00", "estado": "ADELANTADO"})

    def test_27_sostener_el_margen_del_inicio_del_periodo(self):
        r = self.vista_previa({"criterio": "MARGEN", **self.PERIODO})
        a = self.item(r["items"], "A")
        self.assertIncluye(a, {"precioNuevo": "1200.00", "resultado": "SUBE"})
        self.assertIncluye(
            self.item(r["items"], "B"), {"precioNuevo": "2600.00", "resultado": "SIN_CAMBIO"}
        )

    def test_28_el_contador_ve_la_vista_previa_y_la_empleada_no(self):
        datos = {"criterio": "INFLACION", **self.PERIODO}
        self.vista_previa(datos, self.contador)
        self.assertEqual(self.vista_previa(datos, self.empleada, espera=403)["code"], "SIN_PERMISO")

    def test_29_sin_indice_del_indec_el_criterio_de_inflacion_no_inventa_precios(self):
        r = self.vista_previa({"criterio": "INFLACION", "desde": "2020-01", "hasta": "2020-06"})
        self.assertEqual(r["motivo"], "SIN_IPC")
        self.assertEqual(r["resumen"], {"suben": 0, "bajan": 0, "sinCambio": 0, "sinDatos": 3})
        self.assertIncluye(
            self.item(r["items"], "A"), {"precioNuevo": None, "resultado": "SIN_DATOS"}
        )

    # --- HU-08: el asistente consulta la inflación (también depende del IPC) ---

    def plan(self, valor):
        with tenant.como_sistema():
            Comercio.objects.filter(id=self.comercios["a"]).update(plan=valor)

    def test_30_hu_08_precios_frente_a_la_inflacion_e_indicadores_con_los_datos_de_la_pagina(self):
        self.plan("PREMIUM")
        self.addCleanup(self.plan, "PRO")
        guion = [
            respuesta_del_modelo(
                pedido_del_modelo(
                    "inflacion",
                    "precios_frente_a_inflacion",
                    {"desde": "2026-01", "hasta": "2026-06"},
                ),
                pedido_del_modelo("indicadores", "indicadores_economicos", {}),
                pedido_del_modelo("invalida", "precios_frente_a_inflacion", {"desde": "enero"}),
                parar="tool_use",
            ),
            respuesta_del_modelo(
                {"type": "text", "text": "Tus precios subieron 18 % y la inflación 20 %."}
            ),
        ]
        pedidos = []

        def responder(contexto, mensajes, permitir_herramientas):
            # Copia: el servicio sigue agregando mensajes a la misma lista.
            pedidos.append(copy.deepcopy(mensajes))
            return guion[len(pedidos) - 1]

        with (
            mock.patch("inventario.asistente.modelo.responder", responder),
            mock.patch("inventario.asistente.modelo.disponible", return_value=True),
        ):
            r = self.post(
                "/assistant/messages",
                self.ana,
                {"mensaje": "¿Cómo vienen mis precios contra la inflación?"},
                espera=201,
            ).json()
        self.assertEqual(
            r["mensaje"]["fuentes"],
            [
                {"herramienta": "precios_frente_a_inflacion", "nombre": "Precios e inflación"},
                {"herramienta": "indicadores_economicos", "nombre": "Indicadores oficiales"},
            ],
        )

        resultados = pedidos[1][-1]["content"]
        self.assertEqual([x["is_error"] for x in resultados], [False, False, True])
        inflacion, del_asistente, _ = (json.loads(x["content"]) for x in resultados)

        pagina = self.comparacion("?desde=2026-01&hasta=2026-06")
        self.assertIncluye(
            inflacion,
            {
                "desde": "2026-01",
                "hasta": "2026-06",
                "recortadoAlUltimoMesConIpc": False,
                "variaciones": pagina["variaciones"],
                "brechas": pagina["brechas"],
                "motivo": None,
            },
        )
        self.assertIncluye(inflacion["variaciones"], {"misPrecios": "18.00", "ipc": "20.00"})
        self.assertEqual(sorted(x["codigo"] for x in inflacion["productos"]), ["A", "B", "C"])
        # Del más atrasado al más adelantado.
        self.assertIncluye(inflacion["productos"][0], {"codigo": "A", "estado": "ATRASADO"})

        self.assertEqual(del_asistente, self.indicadores(espera=200).json())

    # --- Carga ---

    def test_31_carga_sintetica_5000_productos_y_50000_movimientos_en_menos_de_3_s(self):
        comercio, usuario = self.comercios["c"], self.usuarios["c"]
        productos = [
            Producto(
                id=uuid4(),
                comercio_id=comercio,
                codigo=f"PERF-{i}",
                codigo_normalizado=f"PERF-{i}",
                nombre=f"Producto de carga {i:04d}",
                precio_venta=130,
                alicuota_iva=21,
                costo_reposicion=70,
                stock_actual=100,
                stock_seguridad=10,
            )
            for i in range(5000)
        ]
        meses = list(IPC)

        def fecha_de(n):
            mes, dia = meses[n % len(meses)], n % 28 + 1
            return datetime.fromisoformat(f"{mes}-{dia:02d}T12:00:00-03:00")

        movimientos = (
            Movimiento(
                comercio_id=comercio,
                producto_id=productos[n % len(productos)].id,
                usuario_id=usuario,
                tipo="VENTA",
                cantidad=1,
                efecto_stock=-1,
                stock_resultante=99,
                precio_unitario=121,
                fecha=fecha_de(n),
            )
            for n in range(50000)
        )
        with tenant.como_sistema():
            Producto.todos.bulk_create(productos, batch_size=1000)
            for fecha, precio in [
                ("2025-09-05T12:00:00Z", 100),
                ("2026-01-05T12:00:00Z", 115),
                ("2026-06-05T12:00:00Z", 130),
            ]:
                PrecioVentaHistorial.todos.bulk_create(
                    (
                        PrecioVentaHistorial(
                            comercio_id=comercio,
                            producto_id=p.id,
                            precio_venta=precio,
                            alicuota_iva=21,
                            vigente_desde=datetime.fromisoformat(fecha),
                            origen="INICIAL",
                        )
                        for p in productos
                    ),
                    batch_size=1000,
                )
            Movimiento.todos.bulk_create(movimientos, batch_size=5000)

        consulta = "?desde=2025-09&hasta=2026-08"
        self.comparacion(consulta, self.carla)  # calentamiento
        inicio = time.monotonic()
        r = self.comparacion(consulta, self.carla)
        segundos = time.monotonic() - inicio
        self.assertEqual(len(r["meses"]), 12)
        self.assertEqual(len(r["productos"]), 5000)
        self.assertEqual(r["variaciones"]["misPrecios"], "30.00")
        self.assertLess(segundos, 3)
