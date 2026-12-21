"""Movimientos de stock (HU-10)."""

import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from django.db import connections

import inventario
from inventario import tenant
from inventario.cursor import codificar
from inventario.models import Movimiento, Producto

from .base import Prueba, persona

DIA = timedelta(days=1)


def iso(momento):
    return momento.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + (
        f"{momento.microsecond // 1000:03d}Z"
    )


def hace(dias):
    return iso(datetime.now(timezone.utc) - dias * DIA)


def instante(texto):
    return datetime.fromisoformat(texto)


def claves_sensibles(valor):
    """Las claves del cuerpo (a cualquier profundidad) que empiezan con costo o margen."""
    if isinstance(valor, list):
        return [c for v in valor for c in claves_sensibles(v)]
    if isinstance(valor, dict):
        propias = [k for k in valor if re.match(r"(costo|margen)", k, re.I)]
        return propias + [c for v in valor.values() for c in claves_sensibles(v)]
    return []


class Movimientos(Prueba):
    @classmethod
    def preparar(cls):
        cls.ana, cls.beto = persona("duenio-a"), persona("duenio-b")
        cls.empleada, cls.contador = persona("empleada"), persona("contador")
        cls.comercio_a = cls.comercio(
            cls.ana, plan="PRO", EMPLEADO=cls.empleada, CONTADOR=cls.contador
        )
        cls.comercio_b = cls.comercio(cls.beto)
        cls.filtro = cls.alta(
            cls.ana, "FA-220", "Filtro Aire FA-220", stockInicial=47, stockSeguridad=10
        )

    @classmethod
    def alta(cls, quien, codigo, nombre, **datos):
        return cls.producto(
            quien,
            codigo,
            nombre=nombre,
            precioVenta=3900,
            costoReposicion="2340",
            alicuotaIva=21,
            **datos,
        )

    @classmethod
    def registrar(cls, quien, datos, clave=None, espera=201):
        cabeceras = {"Idempotency-Key": clave} if clave else {}
        return cls.post("/movements", quien, datos, espera=espera, headers=cabeceras)

    @classmethod
    def vender(cls, items, quien=None, clave=None, espera=201):
        cabeceras = {"Idempotency-Key": clave} if clave else {}
        return cls.post(
            "/movements/sale", quien or cls.empleada, {"items": items},
            espera=espera, headers=cabeceras,
        )  # fmt: skip

    def stock(self, id):
        return self.get(f"/products/{id}", self.ana).json()["stockActual"]

    def movimientos(self, consulta, quien=None):
        return self.get(f"/movements?{consulta}", quien or self.ana).json()

    def test_01_cp_10_9_el_alta_de_un_producto_deja_su_ingreso_de_stock_inicial(self):
        self.assertEqual(self.stock(self.filtro), 47)
        r = self.movimientos(f"productoId={self.filtro}")
        self.assertEqual(len(r["items"]), 1)
        self.assertIncluye(
            r["items"][0],
            {
                "tipo": "INGRESO",
                "cantidad": 47,
                "efectoStock": 47,
                "stockResultante": 47,
                "motivo": "STOCK_INICIAL",
                "precioUnitario": None,
                "usuario": {"nombre": self.ana.nombre},
                "producto": {"id": self.filtro, "codigo": "FA-220"},
            },
        )
        sin_stock = self.alta(self.ana, "SIN", "Sin stock inicial")
        self.assertEqual(self.movimientos(f"productoId={sin_stock}")["items"], [])

    def test_02_cp_10_1_la_empleada_registra_una_venta_con_sus_datos(self):
        antes = datetime.now(timezone.utc)
        venta = {"tipo": "VENTA", "productoId": self.filtro, "cantidad": 2}
        r = self.registrar(self.empleada, venta).json()
        self.assertIncluye(
            r,
            {
                "tipo": "VENTA",
                "cantidad": 2,
                "efectoStock": -2,
                "stockResultante": 45,
                "estadoStock": "OK",
                "precioUnitario": "3900.00",
                "motivo": None,
                "corrigeAId": None,
                "anuladoPorId": None,
                "usuario": {"nombre": self.empleada.nombre},
                "producto": {"id": self.filtro, "codigo": "FA-220", "nombre": "Filtro Aire FA-220"},
            },
        )
        self.assertLess(abs(instante(r["fecha"]) - antes), timedelta(seconds=60))
        type(self).venta = r["id"]

    def test_03_cp_10_10_la_venta_conserva_el_costo_y_el_iva_del_momento_y_la_api_no_los_expone(
        self,
    ):
        p = self.alta(self.ana, "FOTO-1", "Foto", stockInicial=5)
        r = self.registrar(self.empleada, {"tipo": "VENTA", "productoId": p, "cantidad": 1}).json()
        self.assertNotIn("costoUnitario", r)
        al_vender = self.get(f"/products/{p}", self.ana).json()
        self.patch(
            f"/products/{p}", self.ana, {"costoReposicion": 9999, "alicuotaIva": 10.5}
        )

        with tenant.como_sistema():
            movs = list(Movimiento.todos.filter(producto_id=p))
        venta = next(m for m in movs if m.tipo == "VENTA")
        self.assertEqual(venta.costo_unitario, Decimal(al_vender["costoReposicion"]))
        self.assertNotEqual(venta.costo_unitario, 9999)
        self.assertEqual(venta.alicuota_iva, Decimal(al_vender["alicuotaIva"]))
        self.assertIsNone(next(m for m in movs if m.tipo == "INGRESO").costo_unitario)

    def test_04_cp_10_2_el_stock_del_producto_refleja_la_venta_de_inmediato(self):
        self.assertEqual(self.stock(self.filtro), 45)
        primero = self.movimientos(f"productoId={self.filtro}")["items"][0]
        self.assertIncluye(primero, {"id": self.venta, "stockResultante": 45})

    def test_05_cp_10_1b_ingreso_de_mercaderia_con_observacion(self):
        r = self.registrar(
            self.ana,
            {
                "tipo": "INGRESO",
                "productoId": self.filtro,
                "cantidad": 30,
                "observacion": "Remito 0001-00004512",
            },
        ).json()
        self.assertIncluye(
            r,
            {
                "efectoStock": 30,
                "stockResultante": 75,
                "observacion": "Remito 0001-00004512",
                "precioUnitario": None,
            },
        )

    def test_06_cp_10_1c_el_ajuste_lleva_motivo_obligatorio_y_admite_cantidad_negativa(self):
        r = self.registrar(
            self.ana,
            {"tipo": "AJUSTE", "productoId": self.filtro, "cantidad": -3, "motivo": "ROTURA"},
        ).json()
        self.assertIncluye(r, {"efectoStock": -3, "stockResultante": 72, "motivo": "ROTURA"})

        sin_motivo = self.registrar(
            self.ana, {"tipo": "AJUSTE", "productoId": self.filtro, "cantidad": -1}, espera=400
        ).json()
        self.assertEqual(sin_motivo["code"], "VALIDACION")
        self.assertIn("motivo", sin_motivo["details"])
        self.assertEqual(self.stock(self.filtro), 72)

    def test_07_cp_10_1d_la_fecha_puede_ser_retroactiva_pero_no_futura(self):
        fecha = hace(2)
        datos = {"tipo": "VENTA", "productoId": self.filtro, "cantidad": 1}
        ok = self.registrar(self.ana, {**datos, "fecha": fecha}).json()
        self.assertEqual(ok["fecha"], fecha)
        self.assertGreater(instante(ok["creadoEn"]), instante(fecha))

        futura = self.registrar(
            self.ana, {**datos, "fecha": hace(-1)}, espera=400
        ).json()
        self.assertIn("fecha", futura["details"])
        self.assertEqual(self.stock(self.filtro), 71)

    def test_08_cp_10_1e_datos_invalidos_400_por_campo_404_inexistente_409_dado_de_baja(self):
        venta = {"tipo": "VENTA", "productoId": self.filtro, "cantidad": 1}
        casos = [
            ({**venta, "cantidad": 0}, "cantidad"),
            ({**venta, "tipo": "INGRESO", "cantidad": -1}, "cantidad"),
            ({**venta, "cantidad": 1.5}, "cantidad"),
            ({**venta, "tipo": "EGRESO"}, "tipo"),
            ({**venta, "observacion": "x" * 201}, "observacion"),
        ]
        for datos, campo in casos:
            r = self.registrar(self.ana, datos, espera=400).json()
            self.assertEqual(r["code"], "VALIDACION")
            self.assertIn(campo, r["details"])

        r = self.registrar(self.ana, {**venta, "productoId": str(uuid4())}, espera=404).json()
        self.assertEqual(r["code"], "NO_ENCONTRADO")

        baja = self.alta(self.ana, "BAJA", "Dado de baja", stockInicial=5)
        self.delete(f"/products/{baja}", self.ana, espera=200)
        r = self.registrar(self.ana, {**venta, "productoId": baja}, espera=409).json()
        self.assertEqual(r["code"], "CONFLICTO")
        self.assertIncluye(r["details"], {"activo": False})

        self.assertEqual(self.stock(self.filtro), 71)

    def test_09_cp_10_3_el_stock_nunca_queda_negativo_venta_y_ajuste_mayores_responden_409(self):
        bujia = self.alta(self.ana, "BI-09", "Bujía", stockInicial=3)

        r = self.registrar(
            self.empleada, {"tipo": "VENTA", "productoId": bujia, "cantidad": 5}, espera=409
        ).json()
        self.assertIncluye(
            r, {"code": "CONFLICTO", "details": {"stockActual": 3, "cantidad": 5}}
        )
        self.assertRegex(r["message"], "(?i)stock suficiente")
        self.assertEqual(self.stock(bujia), 3)

        r = self.registrar(
            self.ana,
            {"tipo": "AJUSTE", "productoId": bujia, "cantidad": -4, "motivo": "INVENTARIO"},
            espera=409,
        ).json()
        self.assertEqual(r["code"], "CONFLICTO")
        self.assertEqual(self.stock(bujia), 3)

        # CP-10.3c: vender exactamente lo disponible deja el producto sin stock.
        r = self.registrar(
            self.empleada, {"tipo": "VENTA", "productoId": bujia, "cantidad": 3}
        ).json()
        self.assertIncluye(r, {"stockResultante": 0, "estadoStock": "SIN_STOCK"})

    def test_10_cp_10_10_una_venta_que_deja_el_stock_bajo_lo_avisa_en_la_respuesta(self):
        aceite = self.alta(
            self.ana, "AM-1L", "Aceite Mineral 1L", stockInicial=11, stockSeguridad=10
        )
        r = self.registrar(
            self.empleada, {"tipo": "VENTA", "productoId": aceite, "cantidad": 2}
        ).json()
        self.assertIncluye(r, {"stockResultante": 9, "estadoStock": "BAJO"})
        bajos = self.get("/products?estado=BAJO", self.ana).json()["items"]
        self.assertIn(aceite, [p["id"] for p in bajos])

    def test_11_cp_10_2b_diez_ventas_en_paralelo_sobre_el_mismo_producto_no_dejan_negativos(self):
        lote = self.alta(self.ana, "LOTE", "Lote", stockInicial=10)
        venta = {"tipo": "VENTA", "productoId": lote, "cantidad": 1}
        respuestas = self.a_la_vez(*[lambda: self.registrar(self.empleada, venta)] * 10)
        self.assertEqual([r.status_code for r in respuestas], [201] * 10)
        resultantes = sorted(r.json()["stockResultante"] for r in respuestas)
        self.assertEqual(resultantes, list(range(10)))
        self.assertEqual(self.stock(lote), 0)

    def test_12_cp_10_4_anular_una_venta_registra_el_ajuste_inverso_y_marca_el_original(self):
        antes = self.stock(self.filtro)
        r = self.post(
            f"/movements/{self.venta}/anular",
            self.ana,
            {"observacion": "Cobrada dos veces"},
            espera=201,
        ).json()
        self.assertIncluye(
            r,
            {
                "tipo": "AJUSTE",
                "cantidad": 2,
                "efectoStock": 2,
                "stockResultante": antes + 2,
                "motivo": "ANULACION",
                "corrigeAId": self.venta,
                "anuladoPorId": None,
                "observacion": "Cobrada dos veces",
                "usuario": {"nombre": self.ana.nombre},
            },
        )
        type(self).ajuste_anulacion = r["id"]
        original = self.get(f"/movements/{self.venta}", self.ana).json()
        self.assertEqual(original["anuladoPorId"], self.ajuste_anulacion)
        self.assertEqual(self.stock(self.filtro), antes + 2)

    def test_13_cp_10_4b_no_se_anula_dos_veces_ni_se_anula_una_anulacion(self):
        for id in [self.venta, self.ajuste_anulacion]:
            r = self.post(f"/movements/{id}/anular", self.ana, espera=409).json()
            self.assertEqual(r["code"], "CONFLICTO")

    def test_14_cp_10_4c_no_existe_edicion_ni_borrado_de_movimientos(self):
        self.patch(f"/movements/{self.venta}", self.ana, {"cantidad": 1}, espera=404)
        self.delete(f"/movements/{self.venta}", self.ana, espera=404)
        self.assertEqual(self.get(f"/movements/{self.venta}", self.ana).json()["cantidad"], 2)

    def test_15_cp_10_4d_solo_el_duenio_anula(self):
        r = self.post(
            f"/movements/{self.ajuste_anulacion}/anular", self.empleada, espera=403
        ).json()
        self.assertEqual(r["code"], "SIN_PERMISO")

    def test_16_cp_10_5_las_ventas_de_los_ultimos_30_dias_de_la_mas_reciente_a_la_mas_antigua(
        self,
    ):
        correa = self.alta(self.ana, "CD-44", "Correa", stockInicial=100)
        for tipo, dias in [("VENTA", 40), ("VENTA", 20), ("INGRESO", 10), ("VENTA", 2)]:
            datos = {"tipo": tipo, "productoId": correa, "cantidad": 1, "fecha": hace(dias)}
            self.registrar(self.ana, datos)
        r = self.movimientos(
            f"productoId={correa}&tipo=VENTA&desde={quote(hace(30))}"
        )
        fechas = [instante(m["fecha"]) for m in r["items"]]
        ahora = datetime.now(timezone.utc)
        self.assertEqual(len(fechas), 2)
        self.assertGreater(fechas[0], fechas[1])
        self.assertLess(ahora - fechas[0], 3 * DIA)
        self.assertGreater(ahora - fechas[1], 19 * DIA)

        r = self.movimientos(
            f"productoId={correa}&desde={quote(hace(30))}&hasta={quote(hace(5))}"
        )
        self.assertEqual([m["tipo"] for m in r["items"]], ["INGRESO", "VENTA"])

    def test_17_cp_10_5b_el_historial_global_se_pagina_por_cursor_sin_repetir_ni_omitir(self):
        todo = self.movimientos("limit=100")
        esperados = [m["id"] for m in todo["items"]]
        self.assertGreater(len(esperados), 5)
        self.assertIsNone(todo["siguienteCursor"])
        for m in todo["items"]:
            self.assertTrue(m["producto"]["codigo"])
            self.assertTrue(m["producto"]["nombre"])
        fechas = [m["fecha"] for m in todo["items"]]
        self.assertEqual(fechas, sorted(fechas, reverse=True))

        vistos, cursor = [], None
        for _ in range(50):
            sufijo = f"&cursor={quote(cursor)}" if cursor else ""
            r = self.movimientos(f"limit=2{sufijo}")
            self.assertLessEqual(len(r["items"]), 2)
            vistos += [m["id"] for m in r["items"]]
            cursor = r["siguienteCursor"]
            if not cursor:
                break
        self.assertEqual(vistos, esperados)
        self.assertIsNone(cursor)

        for malo in ["zzz", codificar("ayer", str(uuid4()))]:
            r = self.get(f"/movements?cursor={malo}", self.ana, espera=400).json()
            self.assertEqual(r["code"], "VALIDACION")

    def test_18_cp_10_5c_rango_de_fechas_invalido(self):
        r = self.get(
            f"/movements?desde={quote(hace(1))}&hasta={quote(hace(5))}", self.ana, espera=400
        ).json()
        self.assertIn("hasta", r["details"])
        r = self.get("/movements?desde=ayer", self.ana, espera=400).json()
        self.assertIn("desde", r["details"])

    def test_19_cp_10_6_la_empleada_registra_y_consulta_sin_ver_costos_ni_margenes(self):
        lista = self.movimientos("", self.empleada)
        self.assertTrue(lista["items"])
        self.assertEqual(claves_sensibles(lista), [])
        venta = next(m for m in lista["items"] if m["tipo"] == "VENTA")
        self.assertEqual(venta["precioUnitario"], "3900.00")

    def test_20_cp_10_6b_el_contador_consulta_pero_no_registra(self):
        self.get("/movements", self.contador)
        self.get(f"/movements/{self.venta}", self.contador)
        r = self.registrar(
            self.contador,
            {"tipo": "VENTA", "productoId": self.filtro, "cantidad": 1},
            espera=403,
        ).json()
        self.assertEqual(r["code"], "SIN_PERMISO")
        self.post(f"/movements/{self.venta}/anular", self.contador, espera=403)

    def test_21_cp_10_8_repetir_la_idempotency_key_devuelve_200_con_el_mismo_movimiento(self):
        idem = self.alta(self.ana, "IDEM", "Idempotente", stockInicial=10)
        venta = {"tipo": "VENTA", "productoId": idem, "cantidad": 1}
        primera = self.registrar(self.empleada, venta, "abc-123").json()
        segunda = self.registrar(self.empleada, venta, "abc-123", espera=200).json()
        self.assertEqual(segunda["id"], primera["id"])
        self.assertEqual(self.stock(idem), 9)

        # Dos envíos simultáneos con la misma clave: uno crea, el otro devuelve el mismo.
        clave = f"par-{uuid4()}"
        a, b = self.a_la_vez(*[lambda: self.registrar(self.empleada, venta, clave, None)] * 2)
        self.assertEqual(sorted([a.status_code, b.status_code]), [200, 201])
        self.assertEqual(a.json()["id"], b.json()["id"])
        self.assertEqual(self.stock(idem), 8)

        larga = self.registrar(self.empleada, venta, "k" * 65, espera=400).json()
        self.assertEqual(larga["code"], "VALIDACION")
        self.assertEqual(self.stock(idem), 8)

    def test_22_cp_10_8b_la_clave_es_por_comercio(self):
        de_b = self.alta(self.beto, "IDEM", "Idempotente de B", stockInicial=5)
        venta = {"tipo": "VENTA", "productoId": de_b, "cantidad": 1}
        r = self.registrar(self.beto, venta, "abc-123").json()
        self.assertEqual(r["stockResultante"], 4)

    def test_23_cp_10_7_acceso_cruzado_404_y_nada_cambia_en_el_otro_comercio(self):
        de_b = self.alta(self.beto, "FA-220", "Filtro de B", stockInicial=8)
        venta = {"tipo": "VENTA", "productoId": de_b, "cantidad": 1}
        mov_b = self.registrar(self.beto, venta).json()["id"]

        self.get(f"/movements/{mov_b}", self.ana, espera=404)
        self.post(f"/movements/{mov_b}/anular", self.ana, espera=404)
        r = self.registrar(self.ana, venta, espera=404).json()
        self.assertEqual(r["code"], "NO_ENCONTRADO")

        lista = self.movimientos("limit=100")
        self.assertNotIn(mov_b, [m["id"] for m in lista["items"]])
        self.assertEqual(self.get(f"/products/{de_b}", self.beto).json()["stockActual"], 7)
        self.assertIsNone(self.get(f"/movements/{mov_b}", self.beto).json()["anuladoPorId"])
        self.assertNotEqual(self.comercio_b, self.comercio_a)

    def test_24_cp_10_9b_el_backfill_da_su_ingreso_inicial_a_los_productos_anteriores_a_hu_10(
        self,
    ):
        # Un producto "viejo": con stock pero sin movimientos, como los creados antes de HU-10.
        with tenant.como_sistema():
            viejo = Producto.todos.create(
                comercio_id=self.comercio_a,
                codigo="VIEJO",
                codigo_normalizado="VIEJO",
                nombre="Anterior a HU-10",
                precio_venta=100,
                alicuota_iva=21,
                costo_reposicion=60,
                stock_actual=12,
                creado_en=datetime.now(timezone.utc) - 90 * DIA,
            )
            viejo.refresh_from_db()  # la columna guarda milisegundos
        antes = len(self.movimientos("limit=100")["items"])

        sql = (Path(inventario.__file__).parent / "sql" / "inicial.sql").read_text(encoding="utf-8")
        backfill = sql[sql.index('INSERT INTO "movimiento"') :].split(";")[0]
        # Acotado a este comercio para no tocar los productos de las demás clases de pruebas.
        with connections["duenio"].cursor() as c:
            c.execute(backfill + ' AND p."comercio_id" = %s', [str(self.comercio_a)])

        r = self.movimientos(f"productoId={viejo.id}")
        self.assertEqual(len(r["items"]), 1)
        self.assertIncluye(
            r["items"][0],
            {
                "tipo": "INGRESO",
                "cantidad": 12,
                "stockResultante": 12,
                "motivo": "STOCK_INICIAL",
                "fecha": iso(viejo.creado_en),
                "usuario": {"nombre": self.ana.nombre},
            },
        )
        # Los productos que ya tenían historial no reciben un segundo STOCK_INICIAL.
        self.assertEqual(len(self.movimientos("limit=100")["items"]), antes + 1)

    def test_25_cp_10_12_una_venta_de_varios_productos_se_registra_entera_o_no_se_registra(self):
        a = self.alta(self.ana, "MV-A", "Uno", stockInicial=5)
        b = self.alta(self.ana, "MV-B", "Dos", stockInicial=2)
        items = [{"productoId": b, "cantidad": 1}, {"productoId": a, "cantidad": 3}]
        clave = str(uuid4())
        dos = self.a_la_vez(*[lambda: self.vender(items, clave=clave, espera=None)] * 2)
        self.assertEqual(sorted(r.status_code for r in dos), [200, 201])
        for r in dos:
            r = r.json()
            self.assertEqual(r["total"], "15600.00")
            self.assertEqual([m["producto"]["id"] for m in r["items"]], [b, a])
            self.assertIncluye(r["items"][0], {"tipo": "VENTA", "canal": "LOCAL"})
        self.assertEqual([self.stock(a), self.stock(b)], [2, 1])

        falta = self.vender(
            [{"productoId": a, "cantidad": 1}, {"productoId": b, "cantidad": 9}], espera=409
        ).json()
        self.assertIn("Dos", falta["message"])
        self.assertEqual([self.stock(a), self.stock(b)], [2, 1])

        self.vender([], espera=400)
        self.vender([items[0], items[0]], espera=400)
        self.vender([{"productoId": a, "cantidad": 0}], espera=400)
        self.vender(items, clave="x" * 61, espera=400)
        self.vender(items, self.contador, espera=403)
        self.vender(items, self.beto, espera=404)

    def test_26_cp_10_8c_repetir_a_la_vez_la_venta_que_agota_el_stock_devuelve_la_misma(self):
        p = self.alta(self.ana, "ULT", "Última", stockInicial=1)
        clave = str(uuid4())
        venta = {"tipo": "VENTA", "productoId": p, "cantidad": 1}
        a, b = self.a_la_vez(*[lambda: self.registrar(self.empleada, venta, clave, None)] * 2)
        self.assertEqual(sorted([a.status_code, b.status_code]), [200, 201])
        self.assertEqual(a.json()["id"], b.json()["id"])
        self.assertEqual(self.stock(p), 0)
