"""Consultas del asistente (HU-08): esquemas, validación de la entrada y forma del resultado."""

import json
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock
from uuid import UUID

from inventario import errores
from inventario.asistente import herramientas as h
from inventario.asistente.herramientas import DEFINICIONES, ejecutar

from .base import Prueba

UUID_1 = UUID("3f0e2a54-6a59-4a0e-9d0f-0d1a5f1f3c11")
UUID_2 = UUID("8b1d7c10-4c2e-4f6a-9a55-2f0b7f3e9d22")
NOMBRES = [
    "resumen_rentabilidad",
    "productos_mas_rentables",
    "productos_mas_vendidos",
    "buscar_productos",
    "alertas_de_reposicion",
    "perdidas_por_falta_de_stock",
    "stock_parado",
    "gastos_del_periodo",
    "precios_frente_a_inflacion",
    "indicadores_economicos",
    "buscar_proveedores",
    "comparar_proveedores",
    "preparar_orden",
]


def utc(*partes):
    return datetime(*partes, tzinfo=timezone.utc)


class Herramientas(Prueba):
    def consultar(self, nombre, entrada, usuario=None):
        """(datos, hubo error, acción) de una consulta."""
        contenido, error, accion = ejecutar(nombre, entrada, usuario)
        return json.loads(contenido), error, accion

    def assertRechaza(self, nombre, entrada):
        datos, error, _ = self.consultar(nombre, entrada)
        self.assertTrue(error, entrada)
        self.assertRegex(datos["error"], "no son válidos")

    def test_01_define_las_trece_consultas_con_su_esquema_de_entrada(self):
        self.assertEqual([d["name"] for d in DEFINICIONES], NOMBRES)
        for d in DEFINICIONES:
            self.assertGreater(len(d["description"]), 20)
            self.assertEqual(d["input_schema"]["type"], "object")
            self.assertNotIn("$schema", d["input_schema"])
            # El modelo nunca indica el comercio: lo fija el pedido.
            self.assertNotRegex(json.dumps(d["input_schema"]), "(?i)comercio")
        por_nombre = {d["name"]: d for d in DEFINICIONES}
        top = por_nombre["productos_mas_rentables"]
        self.assertEqual(top["input_schema"]["required"], ["desde", "hasta"])
        self.assertRegex(top["description"], "no por unidades")
        vendidos = por_nombre["productos_mas_vendidos"]
        self.assertEqual(vendidos["input_schema"]["required"], ["desde", "hasta"])
        self.assertEqual(
            vendidos["input_schema"]["properties"]["criterio"]["enum"], ["UNIDADES", "FACTURACION"]
        )
        self.assertRegex(vendidos["description"], "no por ganancia")

    def test_02_cp_08_7e_mas_vendidos_con_un_periodo_invalido_vuelve_como_error(self):
        entradas = [
            {"desde": "2026-09-16", "hasta": "2026-09-01"},
            {"desde": "2026-02-30", "hasta": "2026-03-01"},
            {"desde": "2025-09-01", "hasta": "2026-09-30"},
            {"desde": "2026-09-01", "hasta": "2026-09-15", "criterio": "GANANCIA"},
        ]
        with mock.patch.object(h.rentabilidad, "ventas_por_producto") as ventas:
            for entrada in entradas:
                with self.subTest(entrada):
                    self.assertRechaza("productos_mas_vendidos", entrada)
        ventas.assert_not_called()

    def test_03_mas_vendidos_trae_totales_y_participacion_por_unidades_si_no_se_indica(self):
        def producto(id, codigo, nombre):
            return SimpleNamespace(
                id=id, codigo=codigo, nombre=nombre, activo=True, alicuota_iva=Decimal(21)
            )

        vendido = {UUID_1: (40, Decimal("484000.00")), UUID_2: (120, Decimal("290400.00"))}
        productos = [producto(UUID_1, "FA-220", "Filtro"), producto(UUID_2, "AC-5L", "Aceite")]
        with (
            mock.patch.object(
                h.rentabilidad, "ventas_por_producto", return_value=vendido
            ) as ventas,
            mock.patch.object(h, "Producto") as modelo,
        ):
            modelo.objects.filter.return_value = productos
            datos, error, _ = self.consultar(
                "productos_mas_vendidos", {"desde": "2026-09-16", "hasta": "2026-09-30"}
            )
            self.assertFalse(error)
            ventas.assert_called_once_with(utc(2026, 9, 16, 3), utc(2026, 10, 1, 3))
            self.assertIncluye(
                datos,
                {
                    "desde": "2026-09-16",
                    "hasta": "2026-09-30",
                    "criterio": "UNIDADES",
                    "totalUnidades": 160,
                    "totalFacturacionNeta": "640000.00",
                    "productos": [
                        {
                            "codigo": "AC-5L",
                            "unidadesVendidas": 120,
                            "participacionUnidadesPct": 75,
                            "participacionFacturacionPct": 37.5,
                        },
                        {
                            "codigo": "FA-220",
                            "unidadesVendidas": 40,
                            "participacionUnidadesPct": 25,
                            "participacionFacturacionPct": 62.5,
                        },
                    ],
                },
            )
            datos, _, _ = self.consultar(
                "productos_mas_vendidos",
                {
                    "desde": "2026-09-16",
                    "hasta": "2026-09-30",
                    "criterio": "FACTURACION",
                    "cantidad": 1,
                },
            )
            self.assertIncluye(
                datos,
                {
                    "criterio": "FACTURACION",
                    "productos": [
                        {
                            "codigo": "FA-220",
                            "facturacionNeta": "400000.00",
                            "participacionFacturacionPct": 62.5,
                            "participacionUnidadesPct": 25,
                        }
                    ],
                },
            )

    def test_04_cp_08_8c_las_consultas_de_stock_rechazan_periodos_invalidos(self):
        casos = [
            ("perdidas_por_falta_de_stock", 45),
            ("perdidas_por_falta_de_stock", 180),
            ("stock_parado", 365),
            ("stock_parado", "noventa"),
        ]
        with (
            mock.patch.object(h.quiebres, "calcular") as quiebres,
            mock.patch.object(h.stock_parado, "calcular") as parado,
        ):
            for nombre, dias in casos:
                with self.subTest(nombre=nombre, dias=dias):
                    self.assertRechaza(nombre, {"dias": dias})
        quiebres.assert_not_called()
        parado.assert_not_called()

    def test_05_las_perdidas_por_falta_de_stock_traen_totales_y_la_aclaracion(self):
        calculo = {
            "desde": utc(2026, 9, 2),
            "hasta": utc(2026, 10, 2),
            "totales": {
                "gananciaPerdida": "4000.00",
                "ventaPerdida": "10000.00",
                "unidadesPerdidas": "10.0",
                "productosAfectados": 1,
                "enCurso": 1,
            },
            "items": [
                {
                    "producto": {"id": UUID_1, "codigo": "D-4000", "nombre": "Producto D"},
                    "quiebres": 1,
                    "diasSinStock": 5,
                    "enCurso": True,
                    "inicioUltimo": "2026-09-27T00:00:00.000Z",
                    "demandaDiaria": "2.0",
                    "unidadesPerdidas": "10.0",
                    "ventaPerdida": "10000.00",
                    "gananciaPerdida": "4000.00",
                    "motivo": None,
                }
            ],
        }
        with mock.patch.object(h.quiebres, "calcular", return_value=calculo) as calcular:
            datos, error, _ = self.consultar("perdidas_por_falta_de_stock", {})
        self.assertFalse(error)
        calcular.assert_called_once_with(30)
        self.assertRegex(datos["aclaracion"], "estimaciones")
        self.assertIncluye(
            datos,
            {
                "dias": 30,
                "totales": {"gananciaPerdida": "4000.00", "productosAfectados": 1},
                "productos": [
                    {"codigo": "D-4000", "sigueSinStock": True, "gananciaPerdida": "4000.00"}
                ],
                "hayMas": False,
            },
        )

    def test_06_el_stock_parado_trae_10_productos_con_90_dias_por_defecto(self):
        item = {
            "producto": {"id": UUID_1, "codigo": "S-PARADO", "nombre": "Producto S"},
            "stock": 10,
            "costoReposicion": "2100.00",
            "capitalParado": "21000.00",
            "ultimaVenta": "2026-06-04T00:00:00.000Z",
            "diasSinVender": 120,
        }
        calculo = {
            "desde": utc(2026, 7, 4),
            "hasta": utc(2026, 10, 2),
            "totales": {"capitalParado": "21000.00", "productos": 11, "unidades": 110},
            "items": [item] * 11,
        }
        with mock.patch.object(h.stock_parado, "calcular", return_value=calculo) as calcular:
            datos, _, _ = self.consultar("stock_parado", {})
            calcular.assert_called_once_with(90)
            self.assertEqual(len(datos["productos"]), 10)
            self.assertIncluye(
                datos,
                {
                    "totales": {"capitalParado": "21000.00"},
                    "productos": [
                        {"codigo": "S-PARADO", "capitalParado": "21000.00", "diasSinVender": 120}
                    ]
                    * 10,
                    "hayMas": True,
                },
            )
            self.consultar("stock_parado", {"dias": 180})
            calcular.assert_called_with(180)

    def test_07_una_consulta_que_no_existe_o_con_datos_invalidos_vuelve_como_error(self):
        datos, error, _ = self.consultar("borrar_todo", {})
        self.assertTrue(error)
        self.assertRegex(datos["error"], "No existe la consulta")

        entradas = [
            {"desde": "2026-09-16", "hasta": "2026-09-01"},
            {"desde": "2026-02-30", "hasta": "2026-03-01"},
            {"desde": "2024-01-01", "hasta": "2026-09-01"},
            {"desde": "16/09/2026", "hasta": "30/09/2026"},
            {"desde": "2026-09-01", "hasta": "2026-09-15", "cantidad": 50},
            None,
        ]
        with (
            mock.patch.object(h.rentabilidad, "top") as top,
            mock.patch.object(h.ordenes, "crear") as crear,
        ):
            for entrada in entradas:
                with self.subTest(entrada):
                    self.assertRechaza("productos_mas_rentables", entrada)
            item = {"productoId": str(UUID_2), "cantidad": 0}
            orden = {"proveedorId": str(UUID_1), "items": [item]}
            self.assertRechaza("preparar_orden", orden)
        top.assert_not_called()
        crear.assert_not_called()

    def test_08_convierte_las_fechas_a_instantes_de_buenos_aires_con_el_ultimo_dia_inclusive(self):
        with mock.patch.object(h.rentabilidad, "top", return_value=[]) as top:
            _, error, _ = self.consultar(
                "productos_mas_rentables", {"desde": "2026-09-16", "hasta": "2026-09-30"}
            )
        self.assertFalse(error)
        top.assert_called_once_with(utc(2026, 9, 16, 3), utc(2026, 10, 1, 3), 5)

    def test_09_el_resumen_usa_los_gastos_del_mes_solo_si_el_rango_es_un_mes_calendario(self):
        with mock.patch.object(
            h.rentabilidad, "resumen_entre", return_value={"unidadesVendidas": 0}
        ) as resumen:
            self.consultar("resumen_rentabilidad", {"desde": "2026-09-01", "hasta": "2026-09-30"})
            self.consultar("resumen_rentabilidad", {"desde": "2026-09-16", "hasta": "2026-10-02"})
        self.assertEqual(
            [(c.args[2], c.kwargs["por_unidad"]) for c in resumen.call_args_list],
            [("2026-09", False), ("2026-10", True)],
        )
        self.assertTrue(h._es_mes_completo(date(2026, 2, 1), date(2026, 2, 28)))
        self.assertFalse(h._es_mes_completo(date(2028, 2, 1), date(2028, 2, 28)))
        self.assertFalse(h._es_mes_completo(date(2026, 9, 1), date(2026, 10, 31)))

    def test_10_recorta_los_resultados_a_10_filas(self):
        # La comparación ya viene del más atrasado al más adelantado.
        comparacion = {
            "desde": "2026-04",
            "hasta": "2026-09",
            "recortado": False,
            "variaciones": {},
            "brechas": {},
            "motivo": None,
            "productos": [
                {
                    "producto": {"id": UUID_1, "codigo": f"P-{i}", "nombre": f"Producto {i}"},
                    "precioInicial": "100.00",
                    "precioFinal": "110.00",
                    "variacionPrecio": "10.00",
                    "variacionCosto": "12.00",
                    "variacionReal": str(-i),
                    "estado": "ATRASADO" if i > 2 else "ALINEADO",
                    "precioSugeridoInflacion": "120.00",
                }
                for i in range(24, -1, -1)
            ],
        }
        with mock.patch.object(h.inflacion, "comparar", return_value=comparacion):
            datos, _, _ = self.consultar("precios_frente_a_inflacion", {})
        self.assertEqual(len(datos["productos"]), 10)
        self.assertEqual(datos["productos"][0]["codigo"], "P-24")
        self.assertEqual(datos["productosAtrasados"], 22)

        with (
            mock.patch.object(h.productos, "filtrar") as filtrar,
            mock.patch.object(h, "por_nombre", return_value=([], None)) as pagina,
        ):
            self.consultar("buscar_productos", {"q": "filtro"})
        filtrar.assert_called_once_with({"activo": "true", "q": "filtro"})
        pagina.assert_called_once_with(filtrar.return_value, None, 10)

    def test_11_buscar_proveedores_no_devuelve_correo_telefono_ni_cuit(self):
        proveedor = SimpleNamespace(
            id=UUID_1,
            nombre="Distribuidora Norte",
            contacto="Marta",
            email="ventas@norte.com",
            telefono="11-5555-0001",
            cuit="30-12345678-9",
            lead_time_dias=5,
            confiabilidad=3,
            notas="Cobra los martes",
        )
        with (
            mock.patch.object(h, "Proveedor"),
            mock.patch.object(h, "por_nombre", return_value=([proveedor], None)),
            mock.patch.object(h.whatsapp, "canal_de", return_value="EMAIL"),
        ):
            contenido, _, _ = ejecutar("buscar_proveedores", {"q": "norte"}, None)
        self.assertEqual(
            json.loads(contenido),
            {
                "proveedores": [
                    {
                        "id": str(UUID_1),
                        "nombre": "Distribuidora Norte",
                        "plazoEntregaDias": 5,
                        "confiabilidad": 3,
                        "puedeRecibirOrdenes": True,
                    }
                ],
                "hayMas": False,
            },
        )
        self.assertNotRegex(contenido, "ventas@norte|5555|12345678|Marta|martes")

    def test_12_preparar_orden_crea_el_borrador_y_devuelve_la_accion_para_el_duenio(self):
        orden = SimpleNamespace(
            id=UUID_1,
            numero=7,
            estado="BORRADOR",
            proveedor=SimpleNamespace(nombre="Norte", email="ventas@norte.com"),
            total_neto=Decimal("46800.00"),
        )
        usuario = object()
        with mock.patch.object(h.ordenes, "crear", return_value=orden) as crear:
            entrada = {
                "proveedorId": str(UUID_2),
                "items": [{"productoId": str(UUID_1), "cantidad": 20}],
            }
            contenido, error, accion = ejecutar("preparar_orden", entrada, usuario)
        self.assertFalse(error)
        crear.assert_called_once()
        datos, quien = crear.call_args.args
        self.assertEqual(
            datos, {"proveedorId": UUID_2, "items": [{"productoId": UUID_1, "cantidad": 20}]}
        )
        self.assertIs(quien, usuario)
        self.assertEqual(
            accion,
            {
                "tipo": "ORDEN_BORRADOR",
                "ordenId": str(UUID_1),
                "numero": "OC-0007",
                "proveedor": "Norte",
            },
        )
        self.assertIncluye(json.loads(contenido), {"estado": "BORRADOR", "numero": "OC-0007"})
        self.assertNotRegex(contenido, "ventas@norte")

    def test_13_un_error_del_servicio_vuelve_con_su_mensaje_uno_inesperado_sin_detalles(self):
        mensaje = "No encontramos ese producto en tu comercio."
        with mock.patch.object(h.productos, "obtener", side_effect=errores.no_encontrado(mensaje)):
            self.assertEqual(
                self.consultar("comparar_proveedores", {"productoId": str(UUID_1)}),
                ({"error": mensaje}, True, None),
            )

        roto = Exception("connection terminated: host db-7")
        with (
            mock.patch.object(h.gastos, "resumen", side_effect=roto),
            self.assertLogs(h.log, "ERROR"),
        ):
            contenido, error, _ = ejecutar("gastos_del_periodo", {"mes": "2026-09"}, None)
        self.assertTrue(error)
        self.assertNotIn("db-7", contenido)
