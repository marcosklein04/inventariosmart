from rest_framework.response import Response

from .. import errores
from ..api import Vista, permite
from ..cursor import por_fecha
from . import serializers as s
from . import services

CLAVE_MAX = 64


def leer_clave(request, maximo):
    clave = request.headers.get("Idempotency-Key", "").strip()
    if len(clave) > maximo:
        raise errores.validacion(
            "La cabecera Idempotency-Key no es válida.",
            {"Idempotency-Key": f"Debe tener hasta {maximo} caracteres."},
        )
    return clave or None


class Movimientos(Vista):
    def get(self, request):
        q = self.consulta(s.ConsultaSerializer)
        consulta = services.con_datos()
        columnas = {
            "productoId": "producto_id",
            "tipo": "tipo",
            "desde": "fecha__gte",
            "hasta": "fecha__lte",
        }
        consulta = consulta.filter(**{col: q[c] for c, col in columnas.items() if c in q})
        filas, siguiente = por_fecha(consulta, "fecha", q.get("cursor"), q["limit"])
        return Response(
            {"items": [services.a_movimiento(m) for m in filas], "siguienteCursor": siguiente}
        )

    @permite("DUENIO", "EMPLEADO")
    def post(self, request):
        clave = leer_clave(request, CLAVE_MAX)
        datos = self.cuerpo(s.MovimientoSerializer)
        (movimiento,), creado = services.una_sola_vez(
            [clave],
            lambda: [
                services.registrar(
                    producto_id=datos["productoId"],
                    tipo=datos["tipo"],
                    cantidad=datos["cantidad"],
                    motivo=datos.get("motivo"),
                    observacion=datos.get("observacion"),
                    fecha=datos.get("fecha"),
                    clave=clave,
                )
            ],
        )
        return Response(services.a_movimiento(movimiento), status=201 if creado else 200)


class Venta(Vista):
    @permite("DUENIO", "EMPLEADO")
    def post(self, request):
        # Cada producto suma su posición a la clave: ":0" a ":99".
        clave = leer_clave(request, CLAVE_MAX - 4)
        datos = self.cuerpo(s.VentaSerializer)
        movimientos, creado = services.vender(
            datos["items"], datos.get("observacion"), datos.get("fecha"), clave
        )
        return Response(services.a_venta(movimientos), status=201 if creado else 200)


class MovimientoDetalle(Vista):
    def get(self, request, id):
        movimiento = services.con_datos().filter(id=self.kwargs["id"]).first()
        if movimiento is None:
            raise errores.no_encontrado(services.NO_ENCONTRADO)
        return Response(services.a_movimiento(movimiento))


class Anular(Vista):
    @permite("DUENIO")
    def post(self, request, id):
        datos = self.cuerpo(s.AnulacionSerializer)
        ajuste = services.anular(self.kwargs["id"], datos.get("observacion"))
        return Response(services.a_movimiento(ajuste), status=201)
