"""Proveedores y listas de precios (HU-02) y canal de contacto del proveedor (HU-16)."""

from io import BytesIO
from urllib.parse import quote
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test.client import BOUNDARY, MULTIPART_CONTENT, encode_multipart
from openpyxl import Workbook

from .base import Prueba, persona


def planilla(contenido, nombre="lista.csv"):
    """Los argumentos de un pedido que sube la planilla en el campo "archivo"."""
    if isinstance(contenido, str):
        contenido = contenido.encode()
    archivo = {"archivo": SimpleUploadedFile(nombre, contenido)} if contenido is not None else {}
    return {"datos": encode_multipart(BOUNDARY, archivo), "content_type": MULTIPART_CONTENT}


class Proveedores(Prueba):
    @classmethod
    def preparar(cls):
        cls.ana, cls.beto = persona("duenio-a"), persona("duenio-b")
        cls.empleada, cls.contador = persona("empleada"), persona("contador")
        cls.comercio(cls.ana, plan="PRO", EMPLEADO=cls.empleada, CONTADOR=cls.contador)
        cls.comercio(cls.beto)
        cls.filtro = cls.insumo(cls.ana, "FA-220", "Filtro Aire FA-220")
        cls.aceite = cls.insumo(cls.ana, "AM-1L", "Aceite Mineral 1L", "800")
        cls.bujia = cls.insumo(cls.ana, "BI-09", "Bujía BI-09", "50")

    @classmethod
    def insumo(cls, quien, codigo, nombre, costo="2100"):
        return cls.producto(
            quien, codigo, nombre=nombre, precioVenta=3900, costoReposicion=costo,
            alicuotaIva=21, stockInicial=5,
        )

    def proveedor(self, quien, espera=201, **datos):
        return self.post("/suppliers", quien, datos, espera=espera).json()

    def ver(self, ruta, quien=None, **opciones):
        return self.get(ruta, quien or self.ana, **opciones).json()

    def modificar(self, ruta, datos, quien=None, espera=None):
        return self.patch(ruta, quien or self.ana, datos, espera=espera).json()

    def cargar(self, proveedor_id, items, quien=None, espera=201):
        ruta = f"/suppliers/{proveedor_id}/prices"
        return self.post(ruta, quien or self.ana, {"items": items}, espera=espera).json()

    def vista_previa(self, proveedor_id, contenido, nombre="lista.csv", espera=200):
        ruta = f"/suppliers/{proveedor_id}/price-list/preview"
        return self.post(ruta, self.ana, espera=espera, **planilla(contenido, nombre)).json()

    def confirmar_lista(self, proveedor_id, items, quien=None, espera=201):
        ruta = f"/suppliers/{proveedor_id}/price-list"
        return self.post(ruta, quien or self.ana, {"items": items}, espera=espera).json()

    def test_01_cp_02_1_alta_y_edicion_de_proveedor_con_defaults(self):
        r = self.proveedor(
            self.ana,
            nombre="Distribuidora Norte",
            email="ventas@norte.com",
            telefono="11-5555-0001",
            leadTimeDias=5,
        )
        self.assertIncluye(
            r,
            {
                "nombre": "Distribuidora Norte",
                "email": "ventas@norte.com",
                "leadTimeDias": 5,
                "confiabilidad": 3,
                "activo": True,
                "cuit": None,
            },
        )
        type(self).norte = r["id"]
        r = self.modificar(
            f"/suppliers/{self.norte}", {"telefono": "11-5555-9999", "contacto": "Marta"}
        )
        self.assertIncluye(r, {"telefono": "11-5555-9999", "contacto": "Marta"})
        lista = self.ver("/suppliers")
        self.assertIn(self.norte, [p["id"] for p in lista["items"]])
        self.assertIsNone(lista["siguienteCursor"])

    def test_02_cp_02_1b_nombre_repetido_sin_distinguir_mayusculas_responde_409(self):
        r = self.proveedor(self.ana, espera=409, nombre="distribuidora norte")
        self.assertIncluye(r, {"code": "CONFLICTO", "details": {"proveedorId": self.norte}})
        self.proveedor(self.beto, nombre="Distribuidora Norte")  # en otro comercio se permite

    def test_03_cp_02_1d_datos_invalidos_nombran_cada_campo(self):
        r = self.proveedor(
            self.ana, espera=400, nombre="", email="no-es-email", leadTimeDias=-1, confiabilidad=6
        )
        self.assertEqual(r["code"], "VALIDACION")
        self.assertEqual(
            sorted(r["details"]), ["confiabilidad", "email", "leadTimeDias", "nombre"]
        )

    def test_04_cp_02_2_y_cp_02_3_lead_time_y_confiabilidad(self):
        ruta = f"/suppliers/{self.norte}"
        r = self.modificar(ruta, {"leadTimeDias": 12, "confiabilidad": 5})
        self.assertIncluye(r, {"leadTimeDias": 12, "confiabilidad": 5})
        self.assertEqual(self.ver(ruta)["leadTimeDias"], 12)
        malo = self.modificar(ruta, {"confiabilidad": 0}, espera=400)
        self.assertIn("confiabilidad", malo["details"])

    def test_05_cp_02_4_y_cp_02_5d_carga_manual_el_primero_queda_como_principal_y_fija_el_costo(
        self,
    ):
        r = self.cargar(self.norte, [{"productoId": self.filtro, "costoNeto": "2100.00"}])
        self.assertEqual(r["productosActualizados"], 1)
        self.assertEqual(len(r["filas"]), 1)
        self.assertIncluye(
            r["filas"][0],
            {
                "costoNeto": "2100.00",
                "origen": "MANUAL",
                "loteId": None,
                "producto": {"id": self.filtro, "codigo": "FA-220"},
                "proveedor": {"id": self.norte, "nombre": "Distribuidora Norte"},
                "usuario": {"nombre": self.ana.nombre},
            },
        )
        p = self.ver(f"/products/{self.filtro}")
        self.assertEqual(
            p["proveedorPrincipal"], {"id": self.norte, "nombre": "Distribuidora Norte"}
        )
        self.assertEqual(p["costoReposicion"], "2100.00")
        vigente = self.ver(f"/suppliers/{self.norte}/prices")
        self.assertEqual(
            [[f["producto"]["codigo"], f["costoNeto"]] for f in vigente["items"]],
            [["FA-220", "2100.00"]],
        )

    def test_06_cp_02_4d_la_vista_previa_clasifica_las_filas_sin_registrar_nada(self):
        r = self.vista_previa(
            self.norte, "Código;Costo\nFA-220;2.340,00\nAM-1L;880\nZZ-999;100\nFA-220;abc\n"
        )
        fila = {f["fila"]: f for f in r["filas"]}
        # El FA-220 de la fila 1 queda inválido porque la fila 4 repite el código; la 4 es
        # inválida por costo.
        self.assertIncluye(fila[1], {"codigo": "FA-220", "estado": "INVALIDA"})
        self.assertRegex(fila[1]["error"], "repetido")
        self.assertIncluye(
            fila[2],
            {
                "codigo": "AM-1L",
                "costoNeto": "880.00",
                "estado": "NUEVO",
                "productoId": self.aceite,
                "nombre": "Aceite Mineral 1L",
                "costoAnterior": None,
            },
        )
        self.assertIncluye(
            fila[3], {"codigo": "ZZ-999", "estado": "SIN_PRODUCTO", "productoId": None}
        )
        self.assertIncluye(fila[4], {"codigo": "FA-220", "estado": "INVALIDA", "costoNeto": None})
        self.assertRegex(fila[4]["error"], "(?i)inválido")
        self.assertEqual(
            r["resumen"],
            {"total": 4, "nuevos": 1, "cambios": 0, "iguales": 0, "sinProducto": 1, "invalidas": 2},
        )

        sin_repetir = self.vista_previa(self.norte, "codigo,costo\nFA-220,2340\nBI-09,50\n")
        self.assertIncluye(
            sin_repetir["filas"][0],
            {"estado": "CAMBIA", "costoAnterior": "2100.00", "costoNeto": "2340.00"},
        )
        self.assertIncluye(sin_repetir["filas"][1], {"estado": "NUEVO", "productoId": self.bujia})
        self.assertEqual(self.ver(f"/products/{self.filtro}")["costoReposicion"], "2100.00")

    def test_07_cp_02_4e_y_cp_02_5_la_confirmacion_registra_el_lote_y_repetirla_no_duplica(self):
        items = [
            {"productoId": self.filtro, "costoNeto": "2340.00"},
            {"productoId": self.aceite, "costoNeto": "880.00"},
        ]
        r = self.confirmar_lista(self.norte, items)
        self.assertIncluye(r, {"insertados": 2, "productosActualizados": 2})
        self.assertRegex(r["loteId"], r"^[0-9a-f-]{36}$")
        self.assertEqual(self.ver(f"/products/{self.filtro}")["costoReposicion"], "2340.00")
        aceite = self.ver(f"/products/{self.aceite}")
        self.assertEqual(aceite["costoReposicion"], "880.00")
        self.assertEqual(aceite["proveedorPrincipal"]["id"], self.norte)

        historial = self.ver(f"/products/{self.filtro}/prices")
        self.assertEqual(
            [[f["origen"], f["costoNeto"]] for f in historial["items"]],
            [["IMPORT", "2340.00"], ["MANUAL", "2100.00"]],
        )
        self.assertEqual(historial["items"][0]["loteId"], r["loteId"])

        repetida = self.confirmar_lista(self.norte, items)
        self.assertIncluye(repetida, {"insertados": 0, "productosActualizados": 0})

    def test_08_cp_02_4g_encabezados_y_decimales_flexibles_tambien_en_xlsx(self):
        libro = Workbook()
        hoja = libro.active
        hoja.title = "Lista"
        hoja.append(["Código", "Costo"])
        hoja.append(["bi-09", "55,50"])
        buffer = BytesIO()
        libro.save(buffer)
        r = self.vista_previa(self.norte, buffer.getvalue(), "lista.xlsx")
        self.assertIncluye(
            r["filas"][0],
            {"codigo": "bi-09", "costoNeto": "55.50", "estado": "NUEVO", "productoId": self.bujia},
        )

    def test_09_cp_02_4f_archivo_invalido(self):
        pdf = self.vista_previa(self.norte, "x", "lista.pdf", espera=400)
        self.assertEqual(pdf["code"], "VALIDACION")
        una_columna = self.vista_previa(self.norte, "FA-220\nAM-1L\n", espera=400)
        self.assertRegex(una_columna["message"], "columnas")
        grande = self.vista_previa(self.norte, "a;b\n" * 700_000, espera=400)
        self.assertRegex(grande["message"], "2 MB")
        sin_archivo = self.vista_previa(self.norte, None, espera=400)
        self.assertIn("archivo", sin_archivo["details"])

    def test_10_cp_02_5b_y_cp_02_4b_un_secundario_no_cambia_el_costo_vigente_e_historial(self):
        type(self).sur = self.proveedor(self.ana, nombre="Repuestos Sur")["id"]
        self.cargar(self.sur, [{"productoId": self.filtro, "costoNeto": 2000}])
        p = self.ver(f"/products/{self.filtro}")
        self.assertEqual(p["costoReposicion"], "2340.00")
        self.assertEqual(p["proveedorPrincipal"]["id"], self.norte)
        ruta = f"/products/{self.filtro}/prices?limit=2"
        historial = self.ver(ruta)
        self.assertEqual(
            [f["proveedor"]["nombre"] for f in historial["items"]],
            ["Repuestos Sur", "Distribuidora Norte"],
        )
        self.assertIsNotNone(historial["siguienteCursor"])
        resto = self.ver(f"{ruta}&cursor={quote(historial['siguienteCursor'], safe='')}")
        self.assertEqual(len(resto["items"]), 1)
        self.assertEqual(resto["items"][0]["costoNeto"], "2100.00")

    def test_11_cp_02_5c_y_cp_01_4d_cambiar_el_proveedor_principal_cambia_el_costo_vigente(self):
        ruta = f"/products/{self.filtro}"
        r = self.modificar(ruta, {"proveedorPrincipalId": self.sur})
        self.assertIncluye(
            r,
            {
                "proveedorPrincipal": {"id": self.sur, "nombre": "Repuestos Sur"},
                "costoReposicion": "2000.00",
            },
        )
        lista = self.ver("/products?q=FA-220")
        self.assertEqual(
            lista["items"][0]["proveedorPrincipal"], {"id": self.sur, "nombre": "Repuestos Sur"}
        )

        ajeno = self.proveedor(self.beto, nombre="De B")["id"]
        self.modificar(ruta, {"proveedorPrincipalId": ajeno}, espera=404)

        sin_proveedor = self.modificar(ruta, {"proveedorPrincipalId": None})
        self.assertIsNone(sin_proveedor["proveedorPrincipal"])
        self.assertEqual(sin_proveedor["costoReposicion"], "2000.00")
        self.modificar(ruta, {"proveedorPrincipalId": self.norte})
        self.assertEqual(self.ver(ruta)["costoReposicion"], "2340.00")

    def test_12_cp_02_5e_el_costo_editado_a_mano_queda_como_fila_manual_del_principal(self):
        r = self.modificar(f"/products/{self.filtro}", {"costoReposicion": "2500"})
        self.assertEqual(r["costoReposicion"], "2500.00")
        historial = self.ver(f"/products/{self.filtro}/prices?limit=1")
        self.assertIncluye(
            historial["items"][0],
            {"origen": "MANUAL", "costoNeto": "2500.00", "proveedor": {"id": self.norte}},
        )

        # Sin proveedor principal, sólo cambia el costo vigente.
        bujia = self.modificar(f"/products/{self.bujia}", {"costoReposicion": "60"})
        self.assertIncluye(bujia, {"costoReposicion": "60.00", "proveedorPrincipal": None})
        self.assertEqual(self.ver(f"/products/{self.bujia}/prices")["items"], [])

    def test_13_cp_02_1c_baja_logica_y_reactivacion_conservan_el_historial(self):
        ruta = f"/suppliers/{self.sur}"
        self.assertFalse(self.delete(ruta, self.ana, espera=200).json()["activo"])
        activos = self.ver("/suppliers")
        self.assertNotIn(self.sur, [p["id"] for p in activos["items"]])
        bajas = self.ver("/suppliers?activo=false")
        self.assertEqual([p["id"] for p in bajas["items"]], [self.sur])
        self.assertEqual(len(self.ver(f"{ruta}/prices")["items"]), 1)
        inactivo = self.cargar(self.sur, [{"productoId": self.filtro, "costoNeto": 1}], espera=409)
        self.assertIncluye(inactivo["details"], {"activo": False})
        conflicto = self.proveedor(self.ana, espera=409, nombre="REPUESTOS SUR")
        self.assertRegex(conflicto["message"], "[Rr]eactiv")
        self.assertTrue(self.modificar(ruta, {"activo": True})["activo"])

    def test_14_cp_02_4c_no_hay_edicion_ni_borrado_de_filas_de_costo(self):
        historial = self.ver(f"/products/{self.filtro}/prices?limit=1")
        ruta = f"/suppliers/{self.norte}/prices/{historial['items'][0]['id']}"
        self.patch(ruta, self.ana, {"costoNeto": 1}, espera=404)
        self.delete(ruta, self.ana, espera=404)

    def test_15_cp_02_7_empleado_y_contador_sin_acceso_a_proveedores_ni_costos(self):
        for quien in (self.empleada, self.contador):
            self.assertEqual(self.ver("/suppliers", quien, espera=403)["code"], "SIN_PERMISO")
            self.get(f"/products/{self.filtro}/prices", quien, espera=403)
            self.proveedor(quien, espera=403, nombre="Hack")
            self.cargar(self.norte, [{"productoId": self.filtro, "costoNeto": 1}], quien, 403)

    def test_16_cp_02_6_acceso_cruzado_404_y_nada_cambia_en_el_otro_comercio(self):
        de_b = self.proveedor(self.beto, nombre="Mayorista B")["id"]
        producto_b = self.insumo(self.beto, "FA-220", "Filtro de B", "1000")
        self.cargar(de_b, [{"productoId": producto_b, "costoNeto": 900}], self.beto)

        self.get(f"/suppliers/{de_b}", self.ana, espera=404)
        self.patch(f"/suppliers/{de_b}", self.ana, {"nombre": "Hack"}, espera=404)
        self.cargar(de_b, [{"productoId": self.filtro, "costoNeto": 1}], espera=404)
        self.cargar(self.norte, [{"productoId": producto_b, "costoNeto": 1}], espera=404)
        self.vista_previa(de_b, "codigo;costo\nFA-220;1\n", espera=404)
        self.confirmar_lista(de_b, [{"productoId": producto_b, "costoNeto": 1}], espera=404)
        self.cargar(self.norte, [{"productoId": str(uuid4()), "costoNeto": 1}], espera=404)

        lista_a = self.ver("/suppliers?limit=100")
        self.assertNotIn(de_b, [p["id"] for p in lista_a["items"]])
        pb = self.ver(f"/products/{producto_b}", self.beto)
        self.assertIncluye(pb, {"costoReposicion": "900.00", "proveedorPrincipal": {"id": de_b}})
        # La vista previa de A no encuentra el FA-220 de B aunque el código coincida.
        previa = self.vista_previa(self.norte, "codigo;costo\nFA-220;1\n")
        self.assertEqual(previa["filas"][0]["productoId"], self.filtro)

    def test_17_cp_16_1_el_telefono_se_normaliza_para_whatsapp_y_se_conserva_como_se_cargo(self):
        casos = [
            ("011 15-2345-6789", "5491123456789"),
            ("+54 9 351 234-5678", "5493512345678"),
            ("0351 15 234 5678", "5493512345678"),
            ("+54 11 2345-6789", "5491123456789"),
            ("4567-8901", None),
        ]
        for i, (telefono, whatsapp) in enumerate(casos):
            r = self.proveedor(self.ana, nombre=f"Canal {i}", telefono=telefono)
            self.assertIncluye(r, {"telefono": telefono, "whatsapp": whatsapp})
            guardado = self.ver(f"/suppliers/{r['id']}")
            self.assertIncluye(guardado, {"telefono": telefono, "whatsapp": whatsapp})
        lista = self.ver("/suppliers?q=Canal")
        self.assertEqual([p["whatsapp"] for p in lista["items"]], [w for _, w in casos])

    def test_18_cp_16_1b_canal_que_corresponde_a_cada_proveedor(self):
        datos = {"email": "ventas@canal.test", "telefono": "011 15-2345-6789"}
        self.assertIncluye(
            self.proveedor(self.ana, nombre="Auto Norte", **datos),
            {"canalPreferido": None, "canal": "EMAIL"},
        )
        self.assertIncluye(
            self.proveedor(self.ana, nombre="Auto Sur", canalPreferido="WHATSAPP", **datos),
            {"canalPreferido": "WHATSAPP", "canal": "WHATSAPP"},
        )
        self.assertIncluye(
            self.proveedor(self.ana, nombre="Auto Este", telefono=datos["telefono"]),
            {"canalPreferido": None, "canal": "WHATSAPP"},
        )
        self.assertIncluye(
            self.proveedor(self.ana, nombre="Auto Oeste"),
            {"canalPreferido": None, "canal": None, "whatsapp": None},
        )

    def test_19_cp_16_1c_el_canal_preferido_necesita_sus_datos(self):
        sin_area = self.proveedor(
            self.ana, espera=400, nombre="Sin área", telefono="4567-8901", canalPreferido="WHATSAPP"
        )
        self.assertEqual(sin_area["code"], "VALIDACION")
        self.assertRegex(sin_area["details"]["canalPreferido"], "código de área")
        sin_email = self.proveedor(self.ana, espera=400, nombre="Sin email", canalPreferido="EMAIL")
        self.assertRegex(sin_email["details"]["canalPreferido"], "email")
        otro = self.proveedor(self.ana, espera=400, nombre="Otro", canalPreferido="OTRO")
        self.assertIn("canalPreferido", otro["details"])

        p = self.proveedor(
            self.ana,
            nombre="Preferencia",
            email="ventas@preferencia.test",
            telefono="0351 15 234 5678",
        )
        ruta = f"/suppliers/{p['id']}"
        self.modificar(ruta, {"canalPreferido": "WHATSAPP"})
        # Quitar el teléfono deja al canal preferido sin datos: se rechaza y nada cambia.
        r = self.modificar(ruta, {"telefono": None}, espera=400)
        self.assertIn("canalPreferido", r["details"])
        self.assertIncluye(
            self.ver(ruta),
            {"telefono": "0351 15 234 5678", "canalPreferido": "WHATSAPP", "canal": "WHATSAPP"},
        )
        # Cambiar las dos cosas a la vez sí se puede, y el canal vuelve a automático.
        ok = self.modificar(ruta, {"telefono": None, "canalPreferido": None})
        self.assertIncluye(ok, {"telefono": None, "canalPreferido": None, "canal": "EMAIL"})
