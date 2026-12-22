"""Carga un comercio de muestra para mostrar la app (videos, demos). Nunca toca uno con datos."""

import random
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from inventario import tenant
from inventario.alertas import services as alertas
from inventario.models import Comercio, Gasto, Producto, Usuario
from inventario.movimientos import services as movimientos
from inventario.productos import services as productos
from inventario.proveedores import services as proveedores
from inventario.campos import ahora

DIAS = 90

PROVEEDORES = [
    ("Distribuidora del Sur", 5),
    ("Mayorista Rivadavia", 3),
    ("Limpieza Total SRL", 7),
]

# código, nombre, categoría, precio, costo, ventas por día, stock que queda hoy, mínimo, proveedor
PRODUCTOS = [
    ("ALM-001", "Yerba Playadito 1 kg", "Almacén", 5200, 3400, 4.0, 38, 12, 0),
    ("ALM-002", "Aceite Natura 1,5 L", "Almacén", 4800, 3300, 2.5, 22, 8, 0),
    ("ALM-003", "Arroz Gallo Oro 1 kg", "Almacén", 1900, 1250, 3.0, 4, 10, 0),
    ("ALM-004", "Fideos Matarazzo 500 g", "Almacén", 1450, 900, 3.5, 41, 12, 0),
    ("ALM-005", "Azúcar Ledesma 1 kg", "Almacén", 1300, 880, 2.5, 0, 8, 0),
    ("BEB-010", "Coca-Cola 2,25 L", "Bebidas", 3900, 2500, 6.0, 55, 20, 1),
    ("BEB-011", "Agua Villavicencio 2 L", "Bebidas", 1600, 900, 5.0, 70, 24, 1),
    ("BEB-012", "Cerveza Quilmes 1 L", "Bebidas", 2800, 1850, 4.0, 9, 18, 1),
    ("BEB-013", "Vino Toro Tinto 1 L", "Bebidas", 2300, 1500, 1.5, 26, 6, 1),
    ("LAC-020", "Leche La Serenísima 1 L", "Lácteos", 1450, 1050, 7.0, 30, 15, 1),
    ("LAC-021", "Yogur Ser 190 g", "Lácteos", 1100, 720, 3.0, 3, 8, 1),
    ("LAC-022", "Queso cremoso x kg", "Lácteos", 9800, 6900, 1.0, 12, 4, 1),
    ("GOL-030", "Galletitas Oreo 118 g", "Golosinas", 1500, 950, 3.0, 35, 12, 0),
    ("GOL-031", "Alfajor Jorgito x6", "Golosinas", 4200, 2900, 1.5, 18, 6, 0),
    ("GOL-032", "Chocolate Águila 150 g", "Golosinas", 3600, 2600, 0.0, 14, 3, 0),
    ("LIM-040", "Lavandina Ayudín 2 L", "Limpieza", 2100, 1300, 1.5, 5, 10, 2),
    ("LIM-041", "Detergente Magistral 750 ml", "Limpieza", 3600, 2400, 1.0, 16, 6, 2),
    ("LIM-042", "Esponja Mortimer x3", "Limpieza", 1800, 1100, 0.0, 25, 4, 2),
]

GASTOS = [("Alquiler del local", 280_000), ("Sueldos", 420_000), ("Luz, gas e internet", 60_000)]

# Ventas más altas que en la tabla y en suba: un comercio que crece se ve mejor en un video.
ESCALA = 2.5
# Los que no están por agotarse quedan con stock de sobra: así las alertas son pocas y creíbles.
HOLGURA = 5


def _mes(fecha, atras):
    """Primer día del mes que está `atras` meses antes de `fecha`."""
    total = fecha.year * 12 + fecha.month - 1 - atras
    return fecha.replace(year=total // 12, month=total % 12 + 1, day=1).date()


class Command(BaseCommand):
    help = "Llena con datos de muestra el comercio de una cuenta nueva (para videos y demos)."

    def add_arguments(self, parser):
        parser.add_argument("email", help="Email de la cuenta, ya registrada en la web.")
        parser.add_argument("--nombre", default="Almacén Don Tito", help="Nombre del comercio.")

    def handle(self, email, nombre, **_):
        with tenant.como_sistema():
            u = Usuario.todos.filter(email__iexact=email.strip()).first()
            if u is None:
                raise CommandError(f"No hay ninguna cuenta con {email}. Registrala primero en la web.")
            # Protección: sólo un comercio vacío. Así nunca se mezclan datos falsos con reales.
            if Producto.todos.filter(comercio_id=u.comercio_id).exists():
                raise CommandError("Ese comercio ya tiene productos: el demo sólo se carga en uno vacío.")
            Comercio.objects.filter(id=u.comercio_id).update(
                nombre=nombre, plan="PREMIUM", onboarding_pendiente=False
            )
        quien = tenant.Tenant(u.comercio_id, u.id, "DUENIO", "PREMIUM")
        with tenant.como_comercio(quien), transaction.atomic():
            self._cargar(u)
        self.stdout.write(f"Listo: {nombre} con {len(PRODUCTOS)} productos y {DIAS} días de ventas.")

    def _cargar(self, u):
        azar = random.Random(7)
        hoy = ahora()
        provs = [
            proveedores.guardar({"nombre": n, "leadTimeDias": dias, "confiabilidad": 4})
            for n, dias in PROVEEDORES
        ]
        for codigo, nombre, cat, precio, costo, ritmo, queda, minimo, prov in PRODUCTOS:
            p = productos.crear(
                {
                    "codigo": codigo,
                    "nombre": nombre,
                    "categoria": cat,
                    "precioVenta": Decimal(precio),
                    "costoReposicion": Decimal(costo),
                    "stockInicial": 0,
                    "stockSeguridad": minimo,
                    "diasAnticipacionAlerta": 3,
                }
            )
            Producto.objects.filter(id=p.id).update(proveedor_principal=provs[prov])
            tendencia = lambda d: 1.3 - 0.6 * d / DIAS  # noqa: E731 (0,7 hace 90 días, 1,3 hoy)
            ventas = [
                (d, n)
                for d in range(DIAS, 0, -1)
                if (n := round(azar.uniform(0.6, 1.4) * ritmo * ESCALA * tendencia(d))) > 0
            ]
            queda = queda * (HOLGURA if queda >= 12 else 1)
            # Entra todo lo que se va a vender más lo que queda hoy, antes de la primera venta.
            movimientos.registrar(
                producto_id=p.id,
                tipo="INGRESO",
                cantidad=sum(n for _, n in ventas) + queda,
                motivo="COMPRA",
                fecha=hoy - timedelta(days=DIAS + 1),
            )
            for d, n in ventas:
                hora = timedelta(hours=azar.randint(9, 20), minutes=azar.randint(0, 59))
                fecha = (hoy - timedelta(days=d)).replace(hour=0, minute=0) + hora
                movimientos.registrar(producto_id=p.id, tipo="VENTA", cantidad=n, fecha=fecha)
        for atras in range(3):
            for concepto, importe in GASTOS:
                Gasto.objects.create(
                    comercio_id=u.comercio_id,
                    usuario=u,
                    concepto=concepto,
                    tipo="FIJO",
                    importe=Decimal(importe),
                    periodo=_mes(hoy, atras),
                    periodicidad="UNICO",
                )
        alertas.recalcular()
