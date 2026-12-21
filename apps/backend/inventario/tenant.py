"""El comercio del pedido en curso (RNF-10). Dos defensas: el manager `objects` filtra por comercio
y, además, la base sólo deja ver sus filas (RLS)."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from django.db import connection, transaction


@dataclass(frozen=True)
class Tenant:
    comercio_id: object
    usuario_id: object
    rol: str
    plan: str


_actual: ContextVar[Tenant | None] = ContextVar("tenant", default=None)


def actual() -> Tenant | None:
    return _actual.get()


def requerido() -> Tenant:
    tenant = _actual.get()
    if tenant is None:
        raise RuntimeError("Sin comercio: esta consulta va dentro de un pedido autenticado.")
    return tenant


def _fijar(comercio_id="", sistema=False):
    # El `true` limita el valor a la transacción: no pasa al pedido siguiente.
    with connection.cursor() as c:
        c.execute(
            "SELECT set_config('app.comercio_id', %s, true), set_config('app.rol_sistema', %s, true)",
            [str(comercio_id), "provisioning" if sistema else ""],
        )


def entrar(tenant: Tenant):
    """Desde acá la transacción en curso sólo ve ese comercio."""
    _actual.set(tenant)
    _fijar(tenant.comercio_id)


def salir():
    _actual.set(None)


@contextmanager
def como_sistema():
    """Transacción que ve todos los comercios: alta de comercios y tareas programadas."""
    with transaction.atomic():
        _fijar(sistema=True)
        yield
        # Si la transacción sigue (es la del pedido), deja de ver los demás comercios.
        previo = _actual.get()
        _fijar(previo.comercio_id if previo else "")


@contextmanager
def como_comercio(tenant: Tenant):
    """Transacción de un comercio fuera de un pedido: tareas programadas y avisos externos."""
    ficha = _actual.set(tenant)
    try:
        with transaction.atomic():
            _fijar(tenant.comercio_id)
            yield
    finally:
        _actual.reset(ficha)
