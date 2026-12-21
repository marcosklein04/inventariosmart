## Why

Un comercio que vende en el local y en Tienda Nube lleva dos stocks. Hoy tiene que cargar a mano en InventarioSmart cada venta online, y bajar a mano en la tienda lo que vendió en el mostrador. Si se olvida, vende algo que no tiene o deja de vender algo que sí tiene, y la rentabilidad del mes queda incompleta.

Esta change conecta la tienda para que las ventas online descuenten stock acá y los cambios de stock lleguen a la tienda. Se empieza por Tienda Nube, sola: Mercado Libre y WooCommerce quedan para cambios propios.

Historia propuesta: **HU-20 "Mi stock en Tienda Nube"** (RF-21), posterior a las 19 HU de las Fases 1 a 3. Los números quedan sujetos a que se registren en el backlog.

**Estado: implementada el 21/12/2026 y probada contra un servidor simulado; falta probarla con una tienda real.** Para usarla necesita la app creada en el portal de socios de Tienda Nube (ver Impact).

## What Changes

- **Conectar la tienda** desde "Integraciones" (DUENIO, plan PRO): autoriza en Tienda Nube y vuelve con la tienda conectada. Se puede desconectar.
- **Vincular productos por SKU:** el `codigo` del producto (RN-05) se compara con el SKU de cada variante. La pantalla muestra los vinculados, los que están en un solo lado y los SKU repetidos.
- **Pedido pagado → ventas:** cada línea entra como `VENTA` con el precio al que se vendió, canal `TIENDANUBE` y el número de pedido.
- **Pedido cancelado → anulación** de esas ventas (RN-07).
- **Cambio de stock → tienda:** cualquier movimiento de un producto vinculado actualiza el stock de su variante.
- **Pedidos para revisar:** si un pedido trae un producto sin vincular o más unidades de las que hay, no se registra nada de ese pedido y queda en una lista con el motivo. El dueño corrige y toca "Registrar".
- **Canal en cada venta:** local o Tienda Nube. El costo y la alícuota del momento ya se guardan (CP-10.10).

### Fuera de alcance

- Crear o editar publicaciones, fotos, descripciones o precios en la tienda.
- Envíos, medios de pago, comisiones y datos de los compradores.
- Tiendas con más de un depósito (multi-inventario): se detectan al conectar y se avisa.
- Mercado Libre, WooCommerce y una capa común para varias plataformas: se evalúa cuando haya una segunda.
- La app móvil: las ventas online se ven en el historial, pero la conexión se maneja en la web (ADR 0024).

## Capabilities

### New Capabilities

- `tiendanube-sync`: conexión, vínculo por SKU, ventas y anulaciones desde pedidos, envío de stock y pedidos para revisar.

### Modified Capabilities

- `stock-movements`: la venta guarda su canal y puede llevar un precio distinto al de lista cuando viene de una tienda.

## Impact

- **API:** módulo `tiendanube`, tres tablas nuevas y una columna en `movimiento`, contrato OpenAPI y cliente.
- **Web:** página "Integraciones" y el canal en el historial de movimientos.
- **Configuración:** `TIENDANUBE_APP_ID`, `TIENDANUBE_CLIENT_SECRET` y `TIENDANUBE_TOKEN_KEY` en Render. Sin ellas la sección avisa que no está disponible y el resto funciona igual, como con el asistente.
- **Sin dependencias nuevas:** `fetch` y `node:crypto`.
- **Lo que tiene que hacer una persona:** crear la cuenta de socio, la app y una tienda de prueba, y cargar las tres variables. Ninguna clave va al repositorio.
