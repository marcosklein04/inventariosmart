## ADDED Requirements

### Requirement: Canal de la venta
El sistema SHALL guardar en cada `VENTA` el canal por el que entró y SHALL mostrarlo en el historial. Las ventas anteriores a esta capacidad SHALL figurar como `LOCAL`.

#### Scenario: CP-10.11 Venta en el local
- **WHEN** se registra una venta desde la web o la app
- **THEN** queda con canal `LOCAL` y el precio de lista
