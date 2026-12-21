"""Importación de productos desde Excel o CSV."""

from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test.client import BOUNDARY, MULTIPART_CONTENT, encode_multipart
from openpyxl import Workbook

from inventario import tenant
from inventario.models import Comercio, Producto

from .base import Prueba, persona

PLANILLA = (
    "codigo;nombre;precio;costo;stock;stock minimo;categoria;iva\n"
    "FA-220;Filtro Aire;3990;2400;10;5;Filtros;21\n"
    "AM-1L;Aceite Mineral 1L;1240;880;8;10;Lubricantes;\n"
    "BI-09;Bujía;950;500;0;2;;\n"
)


class Importacion(Prueba):
    @classmethod
    def preparar(cls):
        cls.a, cls.b = persona("duenio-a"), persona("duenio-b")
        cls.empleada, cls.contador = persona("empleada"), persona("contador")
        equipo = {"EMPLEADO": cls.empleada, "CONTADOR": cls.contador}
        cls.comercio_a = cls.comercio(cls.a, plan="PRO", **equipo)
        cls.comercio_b = cls.comercio(cls.b)
        with tenant.como_sistema():
            Comercio.objects.filter(id=cls.comercio_a).update(iva_default="10.5")
        cls.filtro = cls.producto(
            cls.a, "FA-220", nombre="Filtro viejo", precioVenta=3000, costoReposicion=2000,
            stockInicial=4,
        )

    def preview(self, contenido, nombre="productos.csv", quien=None, espera=200):
        if isinstance(contenido, str):
            contenido = contenido.encode()
        archivo = {"archivo": SimpleUploadedFile(nombre, contenido)}
        return self.post(
            "/import/preview",
            quien or self.a,
            encode_multipart(BOUNDARY, archivo),
            content_type=MULTIPART_CONTENT,
            espera=espera,
        ).json()

    def confirmar(self, filas, quien=None, espera=201):
        return self.post("/import/commit", quien or self.a, {"filas": filas}, espera=espera).json()

    def productos(self, quien=None):
        return self.get("/products?limit=100", quien or self.a, espera=200).json()["items"]

    def producto_de(self, codigo, quien=None):
        return next(p for p in self.productos(quien) if p["codigo"] == codigo)

    def movimientos(self, producto_id):
        r = self.get(f"/movements?productoId={producto_id}", self.a, espera=200)
        return r.json()["items"]

    def test_01_cp_05_1_vista_previa_con_nuevos_y_existentes_sin_tocar_el_catalogo(self):
        r = self.preview(PLANILLA)
        por_codigo = {f["codigo"]: f for f in r["filas"]}
        self.assertIncluye(
            por_codigo["FA-220"],
            {"estado": "ACTUALIZA", "productoId": self.filtro, "stockActual": 4},
        )
        self.assertIncluye(
            por_codigo["FA-220"]["datos"],
            {
                "precioVenta": "3990.00",
                "costoReposicion": "2400.00",
                "alicuotaIva": 21,
                "stockSeguridad": 5,
                "categoria": "Filtros",
            },
        )
        self.assertIncluye(por_codigo["AM-1L"], {"estado": "NUEVO", "productoId": None})
        self.assertIncluye(por_codigo["AM-1L"]["datos"], {"alicuotaIva": 10.5, "stockInicial": 8})
        self.assertEqual(por_codigo["BI-09"]["estado"], "NUEVO")
        self.assertIncluye(
            por_codigo["BI-09"]["datos"],
            {"stockInicial": 0, "categoria": None, "alicuotaIva": 10.5},
        )
        self.assertEqual(
            r["resumen"],
            {
                "total": 3,
                "nuevos": 2,
                "actualizan": 1,
                "invalidas": 0,
                "productosActualesActivos": 1,
                "productosResultantes": 3,
                "limitePlan": None,
                "superaLimite": False,
            },
        )
        self.assertEqual(len(self.productos()), 1)

    def test_02_cp_05_2_errores_por_fila_detectados_antes_de_confirmar(self):
        datos = {"nombre": "Dado de baja", "precioVenta": 1, "costoReposicion": 1}
        baja = self.producto(self.a, "BAJA", **datos)
        self.delete(f"/products/{baja}", self.a, espera=200)

        r = self.preview(
            "codigo;nombre;precio;stock\n"
            "SIN-NOMBRE;;100;1\n"
            "NEG;Precio negativo;-5;1\n"
            "DIEZ;Stock en letras;100;diez\n"
            "baja;Reactivar;100;1\n"
            "REP;Repetido primero;100;1\n"
            "REP;Repetido segundo;200;1\n"
        )
        filas = r["filas"]
        self.assertEqual([f["estado"] for f in filas], ["INVALIDA"] * 5 + ["NUEVO"])
        patrones = [
            "nombre",
            "precioVenta",
            "stockInicial",
            "reactivalo",
            "repetido: se usa la fila 6",
        ]
        for fila, patron in zip(filas, patrones):
            self.assertRegex(fila["error"], patron)
        self.assertIncluye(r["resumen"], {"total": 6, "nuevos": 1, "invalidas": 5})

    def test_03_cp_05_2b_encabezados_y_formatos_flexibles_en_xlsx(self):
        libro = Workbook()
        hoja = libro.active
        hoja.title = "Productos"
        hoja.append(
            ["Código", "Descripción", "Precio de venta", "Costo neto", "Stock inicial",
             "Stock mínimo", "Rubro", "IVA %"]
        )
        hoja.append(["XL-1", "Desde Excel", "3.990,00", 2400.5, 12, 3, "Filtros", 21])
        contenido = BytesIO()
        libro.save(contenido)
        r = self.preview(contenido.getvalue(), "productos.xlsx")
        self.assertIncluye(r["filas"][0], {"estado": "NUEVO", "codigo": "XL-1"})
        self.assertIncluye(
            r["filas"][0]["datos"],
            {
                "precioVenta": "3990.00",
                "costoReposicion": "2400.50",
                "stockInicial": 12,
                "stockSeguridad": 3,
                "categoria": "Filtros",
                "alicuotaIva": 21,
            },
        )

    def test_04_cp_05_2c_archivo_invalido(self):
        self.preview("x", "productos.pdf", espera=400)
        sin_columnas = self.preview("codigo;stock\nA;1\n", espera=400)
        self.assertRegex(sin_columnas["message"], "nombre")
        lineas = ["codigo;nombre;precio", *(f"P-{i};Producto;10" for i in range(5001))]
        self.assertRegex(self.preview("\n".join(lineas), espera=400)["message"], "5000")
        sin_archivo = self.post(
            "/import/preview",
            self.a,
            encode_multipart(BOUNDARY, {}),
            content_type=MULTIPART_CONTENT,
            espera=400,
        ).json()
        self.assertIn("archivo", sin_archivo["details"])

    def test_05_cp_05_4_la_confirmacion_crea_actualiza_y_registra_el_stock_inicial(self):
        previa = self.preview(PLANILLA)
        filas = [f for f in previa["filas"] if f["estado"] != "INVALIDA"]
        self.assertEqual(
            self.confirmar(filas), {"creados": 2, "actualizados": 1, "omitidos": 0, "detalles": []}
        )

        aceite = self.producto_de("AM-1L")
        self.assertIncluye(
            aceite,
            {
                "nombre": "Aceite Mineral 1L",
                "stockActual": 8,
                "stockSeguridad": 10,
                "alicuotaIva": "10.5",
                "categoria": "Lubricantes",
            },
        )
        movimientos = self.movimientos(aceite["id"])
        self.assertEqual(len(movimientos), 1)
        self.assertIncluye(
            movimientos[0],
            {"tipo": "INGRESO", "cantidad": 8, "motivo": "STOCK_INICIAL", "stockResultante": 8},
        )

        bujia = self.producto_de("BI-09")
        self.assertEqual(bujia["stockActual"], 0)
        self.assertEqual(self.movimientos(bujia["id"]), [])

        self.assertIncluye(
            self.producto_de("FA-220"),
            {
                "id": self.filtro,
                "nombre": "Filtro Aire",
                "precioVenta": "3990.00",
                "costoReposicion": "2400.00",
                "stockSeguridad": 5,
                "stockActual": 4,
                "categoria": "Filtros",
                "alicuotaIva": "21",
            },
        )

    def test_06_cp_05_4b_reimportar_no_duplica_ni_genera_movimientos(self):
        previa = self.preview(PLANILLA)
        self.assertIncluye(previa["resumen"], {"nuevos": 0, "actualizan": 3})
        r = self.confirmar(previa["filas"])
        self.assertIncluye(r, {"creados": 0, "actualizados": 3, "omitidos": 0})
        self.assertEqual(len(self.movimientos(self.producto_de("AM-1L")["id"])), 1)
        self.assertEqual(len(self.productos()), 3)

    def test_07_cp_05_1b_sin_las_columnas_opcionales_el_existente_conserva_sus_datos(self):
        antes = self.producto_de("FA-220")
        previa = self.preview("codigo;nombre;precio\nFA-220;Filtro Aire;4100\n")
        self.assertIncluye(
            previa["filas"][0]["datos"],
            {
                "costoReposicion": "2400.00",
                "stockSeguridad": 5,
                "categoria": "Filtros",
                "alicuotaIva": 21,
            },
        )
        self.confirmar(previa["filas"])
        self.assertIncluye(
            self.producto_de("FA-220"),
            {
                "precioVenta": "4100.00",
                "costoReposicion": antes["costoReposicion"],
                "stockSeguridad": antes["stockSeguridad"],
                "categoria": antes["categoria"],
                "alicuotaIva": antes["alicuotaIva"],
            },
        )

    def test_08_cp_05_4d_una_fila_que_dejo_de_ser_valida_se_omite_con_detalle(self):
        previa = self.preview("codigo;nombre;precio\nNUEVO-1;Uno;100\nAM-1L;Aceite;100\n")
        aceite = self.producto_de("AM-1L")["id"]
        self.delete(f"/products/{aceite}", self.a, espera=200)
        r = self.confirmar(previa["filas"])
        self.assertIncluye(r, {"creados": 1, "actualizados": 0, "omitidos": 1})
        self.assertIncluye(r["detalles"][0], {"codigo": "AM-1L"})
        self.assertRegex(r["detalles"][0]["motivo"], "reactivalo")
        self.patch(f"/products/{aceite}", self.a, {"activo": True}, espera=200)

    def test_09_cp_05_3_y_05_4c_limite_del_plan_free_avisa_y_rechaza(self):
        with tenant.como_sistema():
            Producto.todos.bulk_create(
                Producto(
                    comercio_id=self.comercio_b,
                    codigo=f"B-{i}",
                    codigo_normalizado=f"B-{i}",
                    nombre=f"Producto B {i}",
                    precio_venta=100,
                    alicuota_iva=21,
                    costo_reposicion=60,
                )
                for i in range(45)
            )
        planilla = "codigo;nombre;precio\n" + "\n".join(f"N-{i};Nuevo {i};100" for i in range(10))
        previa = self.preview(planilla + "\n", "p.csv", self.b)
        self.assertIncluye(
            previa["resumen"],
            {
                "nuevos": 10,
                "productosActualesActivos": 45,
                "productosResultantes": 55,
                "limitePlan": 50,
                "superaLimite": True,
            },
        )
        bloqueado = self.confirmar(previa["filas"], self.b, espera=402)
        self.assertIncluye(bloqueado, {"code": "PLAN_REQUERIDO", "details": {"planMinimo": "PRO"}})
        self.assertEqual(len(self.productos(self.b)), 45)

        with tenant.como_sistema():
            Comercio.objects.filter(id=self.comercio_b).update(plan="PRO")
        self.assertIncluye(self.confirmar(previa["filas"], self.b), {"creados": 10})
        self.assertEqual(len(self.productos(self.b)), 55)

    def test_10_cp_05_6_roles_y_aislamiento(self):
        self.preview(PLANILLA, "p.csv", self.empleada, espera=403)
        self.preview(PLANILLA, "p.csv", self.contador, espera=403)
        self.confirmar([], self.empleada, espera=403)

        # B también tiene FA-220: la vista previa de A lo clasifica contra el de A.
        self.producto(self.b, "FA-220", nombre="Filtro de B", precioVenta=500, costoReposicion=100)
        previa = self.preview("codigo;nombre;precio\nFA-220;Filtro de A actualizado;4000\n")
        self.assertIncluye(previa["filas"][0], {"estado": "ACTUALIZA", "productoId": self.filtro})
        self.confirmar(previa["filas"])
        de_b = self.producto_de("FA-220", self.b)
        self.assertEqual(de_b["nombre"], "Filtro de B")
        self.assertEqual(de_b["precioVenta"], "500.00")
