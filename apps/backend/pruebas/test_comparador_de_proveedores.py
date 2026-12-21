"""Comparador de proveedores (HU-12)."""

from time import monotonic
from urllib.parse import quote
from uuid import uuid4

from inventario import tenant
from inventario.models import PrecioProveedor, Producto, Proveedor, Usuario

from .base import Prueba, persona


def nombres(proveedores):
    return [p["proveedor"]["nombre"] for p in proveedores]


def de(proveedores, nombre):
    return next(p for p in proveedores if p["proveedor"]["nombre"] == nombre)


def codigos(items):
    return [i["producto"]["codigo"] for i in items]


def insumo(items, codigo):
    return next(i for i in items if i["producto"]["codigo"] == codigo)


class ComparadorDeProveedores(Prueba):
    @classmethod
    def preparar(cls):
        cls.ana, cls.beto, cls.carla = persona("duenio-a"), persona("duenio-b"), persona("duenio-c")
        cls.pro, cls.free = persona("duenio-pro"), persona("duenio-free")
        cls.empleada, cls.contador = persona("empleada"), persona("contador")
        cls.comercio(cls.ana, plan="PREMIUM", EMPLEADO=cls.empleada, CONTADOR=cls.contador)
        cls.comercio(cls.beto, plan="PREMIUM")
        cls.id_c = cls.comercio(cls.carla, plan="PREMIUM")
        cls.comercio(cls.pro, plan="PRO")
        cls.comercio(cls.free)
        cls.prod, cls.prov = {}, {}

        # Comercio A: los insumos de CP-12.1 y CP-12.3.
        for codigo in ["FA-220", "AC-5L", "AM-1L", "BI-09"]:
            cls.prod[codigo] = cls.insumo(codigo, cls.ana)
        cls.prov["Norte"] = cls.nuevo_proveedor("Norte", 5, 3)
        cls.prov["Sur"] = cls.nuevo_proveedor("Sur", 7, 4)
        cls.prov["Este"] = cls.nuevo_proveedor("Este", 2, 5)
        cls.prov["Oeste"] = cls.nuevo_proveedor("Oeste", 1, 5)
        # El primero en cargar un costo queda como proveedor principal (RN-08).
        cls.cargar("Norte", "FA-220", 2340)
        cls.cargar("Sur", "FA-220", 2200)
        cls.cargar("Sur", "FA-220", 2000)
        cls.cargar("Este", "FA-220", 2100)
        cls.cargar("Oeste", "FA-220", 1500)
        cls.delete(f"/suppliers/{cls.prov['Oeste']}", cls.ana, espera=200)
        cls.cargar("Este", "AC-5L", 5000)
        cls.cargar("Norte", "AC-5L", 6000)
        cls.cargar("Norte", "AM-1L", 800)
        datos = {"tipo": "VENTA", "productoId": cls.prod["FA-220"], "cantidad": 60}
        cls.post("/movements", cls.ana, datos, espera=201)

        # Comercio B: plazo 0, empates, sin principal y sin ventas (CP-12.2b y CP-12.3b).
        for codigo in ["P-AB", "P-CD", "SP-1", "SV-1"]:
            cls.prod[codigo] = cls.insumo(codigo, cls.beto)
        cls.prov["A"] = cls.nuevo_proveedor("Prov A", 0, 3, cls.beto)
        cls.prov["B"] = cls.nuevo_proveedor("Prov B", 3, 3, cls.beto)
        cls.prov["C"] = cls.nuevo_proveedor("Prov C", 4, 4, cls.beto)
        cls.prov["D"] = cls.nuevo_proveedor("Prov D", 4, 4, cls.beto)
        cls.cargar("A", "P-AB", 1000, cls.beto)
        cls.cargar("B", "P-AB", 900, cls.beto)
        cls.cargar("D", "P-CD", 1200, cls.beto)
        cls.cargar("C", "P-CD", 1200, cls.beto)
        cls.cargar("A", "SP-1", 1000, cls.beto)
        cls.cargar("B", "SP-1", 900, cls.beto)
        cls.patch(f"/products/{cls.prod['SP-1']}", cls.beto, {"proveedorPrincipalId": None})
        cls.cargar("A", "SV-1", 1000, cls.beto)
        cls.cargar("B", "SV-1", 500, cls.beto)

    @classmethod
    def insumo(cls, codigo, quien):
        return cls.producto(
            quien, codigo, nombre=f"Insumo {codigo}", precioVenta=3900, costoReposicion=2100,
            alicuotaIva=21, stockInicial=100,
        )

    @classmethod
    def nuevo_proveedor(cls, nombre, lead_time, confiabilidad, quien=None):
        datos = {"nombre": nombre, "leadTimeDias": lead_time, "confiabilidad": confiabilidad}
        return cls.post("/suppliers", quien or cls.ana, datos, espera=201).json()["id"]

    @classmethod
    def cargar(cls, proveedor, codigo, costo, quien=None):
        items = [{"productoId": cls.prod[codigo], "costoNeto": costo}]
        ruta = f"/suppliers/{cls.prov[proveedor]}/prices"
        cls.post(ruta, quien or cls.ana, {"items": items}, espera=201)

    def resumen(self, consulta="", quien=None, **opciones):
        return self.get(f"/supplier-comparison{consulta}", quien or self.ana, **opciones).json()

    def comparacion(self, producto_id, quien=None, **opciones):
        ruta = f"/products/{producto_id}/supplier-comparison"
        return self.get(ruta, quien or self.ana, **opciones).json()

    def editar_proveedor(self, nombre, datos):
        self.patch(f"/suppliers/{self.prov[nombre]}", self.ana, datos, espera=200)

    # --- Comparación de un insumo ---

    def test_01_cp_12_1_cp_12_1c_y_cp_12_2_tres_proveedores_puntuados_con_el_ultimo_costo(self):
        r = self.comparacion(self.prod["FA-220"])
        self.assertIncluye(r["producto"], {"id": self.prod["FA-220"], "codigo": "FA-220"})
        self.assertEqual(nombres(r["proveedores"]), ["Este", "Sur", "Norte"])
        self.assertIncluye(
            de(r["proveedores"], "Este"),
            {
                "costoNeto": "2100.00",
                "diferenciaPct": "5.00",
                "esPrincipal": False,
                "puntajePrecio": "95.24",
                "puntajePlazo": "100.00",
                "puntajeConfiabilidad": "100.00",
                "puntaje": "97.14",
                "leadTimeDias": 2,
                "confiabilidad": 5,
            },
        )
        self.assertIncluye(
            de(r["proveedores"], "Sur"),
            {
                "costoNeto": "2000.00",
                "diferenciaPct": "0.00",
                "puntajePrecio": "100.00",
                "puntajePlazo": "37.50",
                "puntajeConfiabilidad": "80.00",
                "puntaje": "81.38",
            },
        )
        self.assertIncluye(
            de(r["proveedores"], "Norte"),
            {
                "costoNeto": "2340.00",
                "diferenciaPct": "17.00",
                "esPrincipal": True,
                "puntajePrecio": "85.47",
                "puntajePlazo": "50.00",
                "puntajeConfiabilidad": "60.00",
                "puntaje": "72.78",
            },
        )
        self.assertIncluye(r["recomendado"], {"id": self.prov["Este"], "nombre": "Este"})
        self.assertIncluye(r["masBarato"], {"id": self.prov["Sur"], "costoNeto": "2000.00"})
        self.assertIncluye(r["principal"], {"id": self.prov["Norte"], "costoNeto": "2340.00"})
        self.assertIncluye(
            r,
            {
                "comparable": True,
                "cambiaProveedor": True,
                "unidades30d": 60,
                "ahorroEstimado": "14400.00",
            },
        )
        self.assertTrue(r["proveedores"][0]["vigenteDesde"])

    def test_02_cp_12_1b_un_solo_proveedor_o_ninguno(self):
        uno = self.comparacion(self.prod["AM-1L"])
        self.assertEqual(len(uno["proveedores"]), 1)
        self.assertIncluye(
            uno["proveedores"][0],
            {
                "puntajePrecio": "100.00",
                "puntajePlazo": "100.00",
                "puntajeConfiabilidad": "60.00",
                "puntaje": "94.00",
            },
        )
        self.assertEqual(uno["recomendado"]["nombre"], "Norte")
        self.assertIncluye(uno, {"comparable": False, "cambiaProveedor": False})

        ninguno = self.comparacion(self.prod["BI-09"])
        self.assertIncluye(
            ninguno,
            {
                "proveedores": [],
                "recomendado": None,
                "masBarato": None,
                "principal": None,
                "comparable": False,
                "cambiaProveedor": False,
                "ahorroEstimado": None,
            },
        )

    def test_03_cp_12_2b_entrega_en_el_dia_y_empates(self):
        ab = self.comparacion(self.prod["P-AB"], self.beto)
        self.assertEqual(de(ab["proveedores"], "Prov A")["puntaje"], "88.00")
        self.assertEqual(de(ab["proveedores"], "Prov B")["puntaje"], "75.25")
        self.assertEqual(ab["recomendado"]["nombre"], "Prov A")
        self.assertEqual(ab["masBarato"]["nombre"], "Prov B")

        cd = self.comparacion(self.prod["P-CD"], self.beto)
        self.assertEqual(nombres(cd["proveedores"]), ["Prov C", "Prov D"])
        self.assertEqual(
            de(cd["proveedores"], "Prov C")["puntaje"], de(cd["proveedores"], "Prov D")["puntaje"]
        )
        self.assertEqual(cd["recomendado"]["nombre"], "Prov C")

    def test_04_un_producto_que_no_existe_o_un_id_mal_formado(self):
        r = self.comparacion(uuid4(), espera=404)
        self.assertEqual(r["code"], "NO_ENCONTRADO")
        self.comparacion("no-es-un-uuid", espera=400)

    # --- Resumen ---

    def test_05_cp_12_3_resumen_totales_y_oportunidades(self):
        todo = self.resumen()
        self.assertEqual(codigos(todo["items"]), ["FA-220", "AC-5L"])
        self.assertIncluye(
            insumo(todo["items"], "FA-220"),
            {
                "proveedores": 3,
                "recomendado": {"nombre": "Este", "costoNeto": "2100.00", "puntaje": "97.14"},
                "masBarato": {"nombre": "Sur"},
                "principal": {"nombre": "Norte", "costoNeto": "2340.00"},
                "cambiaProveedor": True,
                "unidades30d": 60,
                "ahorroEstimado": "14400.00",
            },
        )
        self.assertIncluye(
            insumo(todo["items"], "AC-5L"),
            {
                "proveedores": 2,
                "recomendado": {"nombre": "Este"},
                "principal": {"nombre": "Este"},
                "cambiaProveedor": False,
                "ahorroEstimado": None,
            },
        )
        self.assertEqual(
            todo["totales"], {"comparables": 2, "conCambio": 1, "ahorroEstimado": "14400.00"}
        )
        self.assertIsNone(todo["siguienteCursor"])

        oportunidades = self.resumen("?soloOportunidades=true")
        self.assertEqual(codigos(oportunidades["items"]), ["FA-220"])
        # Los totales no dependen del filtro.
        self.assertEqual(oportunidades["totales"], todo["totales"])

    def test_06_cp_12_3b_sin_proveedor_principal_o_sin_ventas(self):
        r = self.resumen("", self.beto)
        self.assertIncluye(
            insumo(r["items"], "SP-1"),
            {"principal": None, "cambiaProveedor": True, "ahorroEstimado": None},
        )
        self.assertIncluye(
            insumo(r["items"], "SV-1"),
            {
                "recomendado": {"nombre": "Prov B"},
                "principal": {"nombre": "Prov A"},
                "cambiaProveedor": True,
                "unidades30d": 0,
                "ahorroEstimado": None,
            },
        )
        # P-AB ya tiene de principal a su recomendado.
        self.assertEqual(
            r["totales"], {"comparables": 4, "conCambio": 3, "ahorroEstimado": "0.00"}
        )

    def test_07_busqueda_y_paginacion_la_segunda_pagina_continua_donde_termino_la_primera(self):
        primera = self.resumen("?limit=3", self.beto)
        # Sin ahorro estimado, primero los que conviene cambiar y después por nombre.
        self.assertEqual(codigos(primera["items"]), ["P-CD", "SP-1", "SV-1"])
        self.assertIsNotNone(primera["siguienteCursor"])
        cursor = quote(primera["siguienteCursor"], safe="")
        segunda = self.resumen(f"?limit=3&cursor={cursor}", self.beto)
        self.assertEqual(codigos(segunda["items"]), ["P-AB"])
        self.assertIsNone(segunda["siguienteCursor"])

        por_codigo = self.resumen("?q=sv-", self.beto)
        self.assertEqual(codigos(por_codigo["items"]), ["SV-1"])
        por_nombre = self.resumen("?q=insumo%20p-", self.beto)
        self.assertEqual(codigos(por_nombre["items"]), ["P-CD", "P-AB"])
        self.assertEqual(por_nombre["totales"]["comparables"], 4)

    def test_08_parametros_invalidos_responden_400(self):
        filtro = self.resumen("?soloOportunidades=si", espera=400)
        self.assertEqual(filtro["code"], "VALIDACION")
        self.assertIn("soloOportunidades", filtro["details"])
        cursor = self.resumen("?cursor=xx", espera=400)
        self.assertIn("cursor", cursor["details"])
        self.resumen("?limit=0", espera=400)

    # --- Plan, permisos y aislamiento ---

    def test_09_cp_12_5_los_planes_free_y_pro_reciben_402(self):
        for quien in (self.free, self.pro):
            lista = self.resumen("", quien, espera=402)
            self.assertIncluye(
                lista, {"code": "PLAN_REQUERIDO", "details": {"planMinimo": "PREMIUM"}}
            )
            detalle = self.comparacion(self.prod["FA-220"], quien, espera=402)
            self.assertEqual(detalle["details"]["planMinimo"], "PREMIUM")

    def test_10_cp_12_5b_el_contador_y_la_empleada_reciben_403(self):
        for quien in (self.contador, self.empleada):
            self.assertEqual(self.resumen("", quien, espera=403)["code"], "SIN_PERMISO")
            r = self.comparacion(self.prod["FA-220"], quien, espera=403)
            self.assertEqual(r["code"], "SIN_PERMISO")
        self.get("/supplier-comparison", espera=401)

    def test_11_cp_12_5c_un_comercio_no_ve_los_insumos_de_otro(self):
        de_b = self.resumen("", self.beto)
        self.assertEqual(sorted(codigos(de_b["items"])), ["P-AB", "P-CD", "SP-1", "SV-1"])
        ajena = self.comparacion(self.prod["FA-220"], self.beto, espera=404)
        self.assertEqual(ajena["code"], "NO_ENCONTRADO")

    # --- Siempre al día ---

    def test_12_cp_12_4b_dar_de_baja_a_un_proveedor_lo_saca_de_la_comparacion(self):
        self.delete(f"/suppliers/{self.prov['Este']}", self.ana, espera=200)
        r = self.comparacion(self.prod["FA-220"])
        self.assertEqual(nombres(r["proveedores"]), ["Sur", "Norte"])
        self.assertIncluye(
            de(r["proveedores"], "Sur"), {"puntajePlazo": "75.00", "puntaje": "90.75"}
        )
        self.assertIncluye(
            de(r["proveedores"], "Norte"), {"puntajePlazo": "100.00", "puntaje": "85.28"}
        )
        self.assertEqual(r["recomendado"]["nombre"], "Sur")
        # AC-5L se queda con un solo proveedor: ya no es comparable.
        self.assertEqual(codigos(self.resumen()["items"]), ["FA-220"])

        self.editar_proveedor("Este", {"activo": True})
        self.assertEqual(self.comparacion(self.prod["FA-220"])["recomendado"]["nombre"], "Este")

    def test_13_cambiar_el_plazo_o_la_confiabilidad_se_refleja_en_la_consulta_siguiente(self):
        self.editar_proveedor("Sur", {"leadTimeDias": 2, "confiabilidad": 5})
        r = self.comparacion(self.prod["FA-220"])
        # Sur iguala a Este en plazo y confiabilidad y es más barato: 60 + 25 + 15.
        self.assertEqual(de(r["proveedores"], "Sur")["puntaje"], "100.00")
        self.assertEqual(r["recomendado"]["nombre"], "Sur")
        self.editar_proveedor("Sur", {"leadTimeDias": 7, "confiabilidad": 4})

    def test_14_cp_12_4_una_lista_importada_cambia_los_puntajes_y_el_mas_barato(self):
        items = [{"productoId": self.prod["FA-220"], "costoNeto": "1700.00"}]
        ruta = f"/suppliers/{self.prov['Norte']}/price-list"
        res = self.post(ruta, self.ana, {"items": items}, espera=201).json()
        self.assertEqual(res["insertados"], 1)

        r = self.comparacion(self.prod["FA-220"])
        self.assertEqual(nombres(r["proveedores"]), ["Este", "Norte", "Sur"])
        self.assertIncluye(
            de(r["proveedores"], "Norte"),
            {"costoNeto": "1700.00", "diferenciaPct": "0.00", "puntaje": "81.50"},
        )
        self.assertEqual(de(r["proveedores"], "Este")["puntaje"], "88.57")
        self.assertEqual(de(r["proveedores"], "Sur")["puntaje"], "72.38")
        self.assertEqual(r["recomendado"]["nombre"], "Este")
        self.assertEqual(r["masBarato"]["nombre"], "Norte")

    def test_15_cp_12_6_usar_al_recomendado_como_principal_lo_saca_de_las_oportunidades(self):
        antes = self.resumen("?soloOportunidades=true")
        self.assertEqual(codigos(antes["items"]), ["FA-220"])

        editado = self.patch(
            f"/products/{self.prod['FA-220']}",
            self.ana,
            {"proveedorPrincipalId": self.prov["Este"]},
            espera=200,
        ).json()
        self.assertEqual(editado["costoReposicion"], "2100.00")
        self.assertEqual(editado["proveedorPrincipal"]["id"], self.prov["Este"])

        despues = self.resumen("?soloOportunidades=true")
        self.assertEqual(despues["items"], [])
        self.assertEqual(
            despues["totales"], {"comparables": 2, "conCambio": 0, "ahorroEstimado": "0.00"}
        )
        detalle = self.comparacion(self.prod["FA-220"])
        self.assertEqual(detalle["principal"]["nombre"], "Este")
        self.assertFalse(detalle["cambiaProveedor"])

    def test_16_carga_5000_productos_con_3_proveedores_cada_uno_responden_en_menos_de_3_segundos(
        self,
    ):
        proveedores = [
            Proveedor(
                comercio_id=self.id_c,
                nombre=nombre,
                nombre_normalizado=nombre.upper(),
                lead_time_dias=lead_time,
                confiabilidad=confiabilidad,
            )
            for nombre, lead_time, confiabilidad in [
                ("Carga Uno", 5, 3),
                ("Carga Dos", 7, 4),
                ("Carga Tres", 2, 5),
            ]
        ]
        productos = [
            Producto(
                comercio_id=self.id_c,
                codigo=f"CMP-{i}",
                codigo_normalizado=f"CMP-{i}",
                nombre=f"Insumo de carga {i:04d}",
                precio_venta=4000,
                alicuota_iva=21,
                costo_reposicion=2340,
                stock_actual=10,
                stock_seguridad=1,
                proveedor_principal=proveedores[0],
            )
            for i in range(5000)
        ]
        costos = [2340, 2000, 2100]
        with tenant.como_sistema():
            usuario = Usuario.todos.get(email=self.carla.email)
            precios = [
                PrecioProveedor(
                    comercio_id=self.id_c,
                    producto=p,
                    proveedor=pr,
                    costo_neto=costos[j],
                    origen="IMPORT",
                    usuario=usuario,
                )
                for p in productos
                for j, pr in enumerate(proveedores)
            ]
            Proveedor.todos.bulk_create(proveedores)
            Producto.todos.bulk_create(productos, batch_size=1000)
            PrecioProveedor.todos.bulk_create(precios, batch_size=1000)

        inicio = monotonic()
        r = self.resumen("?limit=25", self.carla)
        ms = (monotonic() - inicio) * 1000
        self.assertEqual(
            r["totales"], {"comparables": 5000, "conCambio": 5000, "ahorroEstimado": "0.00"}
        )
        self.assertEqual(len(r["items"]), 25)
        self.assertEqual(r["items"][0]["recomendado"]["nombre"], "Carga Tres")
        self.assertIsNotNone(r["siguienteCursor"])
        self.assertLess(ms, 3000)

        detalle = self.comparacion(productos[0].id, self.carla)
        self.assertEqual(len(detalle["proveedores"]), 3)
