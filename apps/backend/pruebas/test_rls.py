"""Aislamiento entre comercios: manager, seguridad por fila y privilegios del rol app_api."""

from contextlib import contextmanager

from django.apps import apps
from django.db import DatabaseError, connections, transaction

from inventario import tenant
from inventario.models import Comercio, Usuario

from .base import Prueba, persona

DENEGADO = "permission denied|permiso denegado"
SEGURIDAD = "row-level security|seguridad"
# Tablas cuyo rol de la aplicación puede menos que SELECT, INSERT, UPDATE y DELETE (los
# historiales no se modifican: RN-07, RN-08).
PRIVILEGIOS = {
    "movimiento": ["INSERT", "SELECT"],
    "precio_proveedor": ["INSERT", "SELECT"],
    "precio_venta_historial": ["INSERT", "SELECT"],
    "mensaje_asistente": ["INSERT", "SELECT"],
    "cambio_plan": ["INSERT", "SELECT"],
    "alerta": ["INSERT", "SELECT", "UPDATE"],
    "orden_compra": ["INSERT", "SELECT", "UPDATE"],
    "orden_compra_item": ["DELETE", "INSERT", "SELECT", "UPDATE"],
    "reporte_semanal": ["INSERT", "SELECT", "UPDATE"],
    "remarcacion": ["INSERT", "SELECT", "UPDATE"],
    "remarcacion_item": ["INSERT", "SELECT", "UPDATE"],
    "conversacion": ["INSERT", "SELECT", "UPDATE"],
    "indicador_economico": ["INSERT", "SELECT", "UPDATE"],
    "indicador_actualizacion": ["INSERT", "SELECT", "UPDATE"],
}
# Las que no tienen comercio: las lee cualquiera y sólo el sistema las escribe (HU-15).
DE_REFERENCIA = ["indicador_economico", "indicador_actualizacion"]


def tablas_por_comercio():
    """Toda tabla de un modelo con el campo comercio, y la del comercio mismo."""
    modelos = apps.get_app_config("inventario").get_models()
    con_comercio = [m for m in modelos if any(f.name == "comercio" for f in m._meta.fields)]
    tablas = {m._meta.db_table for m in con_comercio}
    return sorted(tablas | {"comercio"})


def consultar(sql, *parametros):
    with connections["default"].cursor() as c:
        c.execute(sql, parametros)
        return c.fetchall()


@contextmanager
def en_comercio(id):
    """Cursor de app_api en una transacción con el comercio fijado, como hace el servidor."""
    with transaction.atomic(), connections["default"].cursor() as c:
        c.execute("SELECT set_config('app.comercio_id', %s, true)", [id])
        yield c


def privilegios(tabla):
    return [
        p
        for p in ["DELETE", "INSERT", "SELECT", "UPDATE"]
        if consultar("SELECT has_table_privilege(current_user, %s, %s)", tabla, p)[0][0]
    ]


class Rls(Prueba):
    @classmethod
    def preparar(cls):
        cls.a, cls.b = persona("duenio-a"), persona("duenio-b")
        me_a, me_b = cls.get("/me", cls.a).json(), cls.get("/me", cls.b).json()
        cls.comercio_a, cls.comercio_b = me_a["comercio"]["id"], me_b["comercio"]["id"]
        cls.usuario_b = me_b["usuario"]["id"]

    def sin_contexto(self, tabla):
        return consultar(f"SELECT count(*) FROM {tabla}")[0][0]

    def test_01_cp_11_5_un_usuario_de_a_solo_lista_los_de_a_y_no_lee_uno_de_b_por_id(self):
        self.assertNotEqual(self.comercio_a, self.comercio_b)
        lista = self.get("/users", self.a, espera=200).json()
        self.assertEqual([u["email"] for u in lista], [self.a.email])
        r = self.patch(f"/users/{self.usuario_b}", self.a, {"activo": True}, espera=404)
        self.assertEqual(r.json()["code"], "NO_ENCONTRADO")

    def test_02_cp_11_5b_una_escritura_cruzada_no_modifica_datos_de_b(self):
        self.patch(f"/users/{self.usuario_b}", self.a, {"rol": "EMPLEADO"}, espera=404)
        self.assertEqual(self.get("/me", self.b, espera=200).json()["rol"], "DUENIO")

    def test_03_cp_11_5c_sin_contexto_la_base_no_devuelve_filas_con_el_rol_app_api(self):
        self.assertEqual(consultar("SELECT current_user")[0][0], "app_api")
        with tenant.como_sistema():
            self.assertGreaterEqual(Usuario.todos.count(), 2)
        self.assertEqual(self.sin_contexto("usuario"), 0)
        self.assertFalse(
            consultar("SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user")[0][0]
        )

    def test_04_cp_11_5c_con_contexto_de_a_la_base_solo_muestra_usuarios_de_a(self):
        with en_comercio(self.comercio_a) as c:
            c.execute("SELECT email FROM usuario")
            self.assertEqual(c.fetchall(), [(self.a.email,)])

    def test_05_el_manager_filtra_por_comercio_y_sin_comercio_falla(self):
        with self.dentro_de(self.a):
            self.assertEqual(list(Usuario.objects.values_list("email", flat=True)), [self.a.email])
        with self.assertRaises(RuntimeError):
            Usuario.objects.count()

    def test_06_comercio_solo_permite_leer_y_actualizar_la_propia_fila(self):
        with self.dentro_de(self.a):
            self.assertEqual([str(c.id) for c in Comercio.objects.all()], [self.comercio_a])
            self.assertEqual(Comercio.objects.filter(id=self.comercio_b).update(nombre="x"), 0)
            self.assertEqual(Comercio.objects.filter(id=self.comercio_a).update(nombre="mío"), 1)
            with self.assertRaisesRegex(DatabaseError, SEGURIDAD), transaction.atomic():
                Comercio.objects.create(nombre="intruso")
        with tenant.como_sistema():
            self.assertNotEqual(Comercio.objects.get(id=self.comercio_b).nombre, "x")

    def test_07_cp_10_7b_cp_13_6b_cp_02_6b_sin_contexto_ninguna_tabla_devuelve_filas(self):
        for tabla in tablas_por_comercio():
            self.assertEqual(self.sin_contexto(tabla), 0, tabla)

    def test_08_cp_10_7c_cp_02_4c_cp_06_6c_cp_15_2d_los_privilegios_del_rol_de_la_aplicacion(self):
        for tabla, esperados in PRIVILEGIOS.items():
            self.assertEqual(privilegios(tabla), esperados, tabla)
        # En movimiento sólo se puede completar la anulación (RN-07).
        columnas = consultar(
            """SELECT attname FROM pg_attribute
            WHERE attrelid = 'movimiento'::regclass AND attnum > 0 AND NOT attisdropped
              AND has_column_privilege(current_user, 'movimiento', attname, 'UPDATE')"""
        )
        self.assertEqual(columnas, [("anulado_por_id",)])

    def test_09_cp_10_7c_el_historial_y_lo_demas_no_se_borra_ni_se_modifica(self):
        sentencias = [
            "DELETE FROM movimiento",
            "UPDATE movimiento SET cantidad = 1",
            "DELETE FROM precio_proveedor",
            "DELETE FROM alerta",
            "DELETE FROM orden_compra",
            "DELETE FROM reporte_semanal",
            "UPDATE precio_venta_historial SET precio_venta = 1",
            "DELETE FROM precio_venta_historial",
            "DELETE FROM remarcacion",
            "UPDATE mensaje_asistente SET contenido = 'x'",
            "DELETE FROM mensaje_asistente",
            "DELETE FROM conversacion",
            "UPDATE cambio_plan SET plan_nuevo = 'FREE'",
            "DELETE FROM cambio_plan",
        ]
        for sentencia in sentencias:
            with self.assertRaisesRegex(DatabaseError, DENEGADO), en_comercio(self.comercio_a) as c:
                c.execute(f"{sentencia} WHERE true")

    def test_10_hu_15_los_indicadores_los_lee_cualquiera_y_solo_el_sistema_los_escribe(self):
        for tabla in DE_REFERENCIA:
            fila = consultar(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s", tabla
            )
            self.assertEqual(fila, [(True, True)], tabla)
        # Lectura sin contexto de comercio: permitida.
        self.assertEqual(self.sin_contexto("indicador_economico"), 0)

        insertar = """INSERT INTO indicador_economico (id, serie, fecha, valor, fuente)
            VALUES (gen_random_uuid(), 'IPC_GENERAL', '1990-01-01', 1, 'PRUEBA-RLS')"""
        # Escritura sin contexto y con contexto de un comercio: rechazada por la política.
        with self.assertRaisesRegex(DatabaseError, SEGURIDAD), transaction.atomic():
            consultar(insertar)
        with self.assertRaisesRegex(DatabaseError, SEGURIDAD), en_comercio(self.comercio_a) as c:
            c.execute(insertar)
        with connections["default"].cursor() as c:
            c.execute("UPDATE indicador_economico SET valor = 0 WHERE true")
            self.assertEqual(c.rowcount, 0)
        with self.assertRaisesRegex(DatabaseError, DENEGADO), transaction.atomic():
            consultar("DELETE FROM indicador_economico WHERE fuente = 'PRUEBA-RLS'")

    def test_11_toda_tabla_de_negocio_tiene_rls_activa_y_forzada(self):
        tablas = tablas_por_comercio()
        filas = consultar(
            "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class"
            " WHERE relname = ANY(%s) ORDER BY relname",
            tablas,
        )
        self.assertEqual(filas, [(t, True, True) for t in tablas])
