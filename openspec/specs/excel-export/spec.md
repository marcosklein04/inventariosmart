# excel-export Specification

## Purpose
Descarga en Excel (`.xlsx`) del inventario, los movimientos y la rentabilidad del mes, lista para compartir, imprimir y seguir trabajando en la planilla.

## Requirements

### Requirement: Descarga de listados en Excel
El sistema SHALL entregar en `.xlsx` el inventario, los movimientos y la rentabilidad del mes con los mismos filtros, cuentas y permisos que en pantalla, sólo con datos del comercio del usuario (RNF-10). La planilla SHALL llevar el nombre del comercio, qué incluye, la fecha de generación, los indicadores principales, montos y fechas como valores de Excel y totales que respetan los filtros que se apliquen en la planilla. Si hay más de 10.000 filas SHALL responder 400 `VALIDACION` y pedir que se acote, en lugar de entregarla incompleta.

#### Scenario: CP-EX.1 Inventario
- **GIVEN** un DUENIO con productos cargados y otro comercio con los suyos
- **WHEN** descarga el inventario
- **THEN** recibe un `.xlsx` sólo con sus productos, con precio, costo, stock, estado y los totales de stock y de stock a costo, y un nombre que empieza con `=` figura como texto

#### Scenario: CP-EX.1b Filtros
- **GIVEN** una búsqueda o un filtro de estado aplicados en pantalla
- **WHEN** descarga la planilla
- **THEN** trae sólo esas filas, y si no hay ninguna lo dice

#### Scenario: CP-EX.2 Movimientos
- **GIVEN** una venta vigente y otra anulada
- **WHEN** descarga los movimientos
- **THEN** figuran las dos, la segunda marcada como "Anulado", y sólo la primera suma en el total vendido

#### Scenario: CP-EX.3 Rentabilidad
- **GIVEN** ventas del mes
- **WHEN** un DUENIO o un CONTADOR descarga la rentabilidad
- **THEN** cada producto tiene los márgenes de RN-01 a RN-03 y los indicadores son los del consolidado del mes

#### Scenario: CP-EX.4 Permisos
- **GIVEN** un EMPLEADO y un CONTADOR
- **WHEN** descargan las planillas
- **THEN** el EMPLEADO recibe el inventario sin columnas de costo y 403 en rentabilidad, y el CONTADOR recibe movimientos y rentabilidad y 403 en inventario
