# ADR 0028 · Tienda Nube: un solo camino para los pedidos y stock en valor absoluto

**Estado:** aceptada · 21/12/2026. HU-20 (RF-21), change `tiendanube-sync`.

## Contexto

Un comercio que vende en el local y en Tienda Nube lleva dos stocks. Los avisos de Tienda Nube llegan repetidos, desordenados y a veces no llegan. Del lado propio, el stock no puede quedar negativo (ADR 0006) y el historial no se modifica (RN-07).

## Decisión

1. **Un solo camino.** El aviso, la sincronización y el botón "Registrar" leen el pedido en Tienda Nube y llaman a la misma función, que deja las ventas de acuerdo con el pedido. Del aviso sólo se usa el número.
2. **Todo o nada.** Las ventas de un pedido van en una transacción, con la fila del pedido bloqueada. Una lectura más vieja que la última aplicada se ignora. Una edición anula lo anterior y registra lo nuevo.
3. **Lo que no se puede registrar queda a la vista.** Sin stock o sin vínculo, el pedido queda para revisar y se avisa en Inicio. No se pierde en silencio ni se permite stock negativo.
4. **Stock en valor absoluto y por diferencia.** Cada 15 segundos se manda lo que no coincide con lo último enviado. Ningún módulo que mueve stock conoce a Tienda Nube.
5. **Se resta lo pedido y no registrado.** No está documentado cuándo descuenta Tienda Nube; así el valor sirve en los dos casos.
6. **El envío lo activa el dueño** después de ver las diferencias.
7. **Credenciales.** El token se guarda con AES-256-GCM, atado al comercio. Los avisos se aceptan sólo con firma HMAC válida. A los pedidos se les piden sólo los campos necesarios: los datos del comprador no llegan.

## Alternativas consideradas

- **Mandar el stock con cada movimiento:** más inmediato, pero obliga a tocar cada lugar que mueve stock y a resolver los reintentos aparte.
- **Mandar la diferencia (`variation`):** un reintento descuenta dos veces.
- **Una capa común para varias plataformas:** se evalúa cuando haya una segunda.

## Consecuencias

- Entre una venta del local y la tienda pasan hasta 15 segundos: en la última unidad puede haber una sobreventa, que queda para revisar.
- Las tareas corren en una sola instancia de la API. Con más de una se repite trabajo, sin duplicar ventas.
- Las tiendas con varios depósitos registran ventas, pero no reciben stock.
- Si cambia `TOKENS_KEY` (antes `TIENDANUBE_TOKEN_KEY`), hay que volver a conectar cada tienda.

## Ampliación · 22/12/2026: Mercado Libre y WooCommerce

El mismo camino sirve a las tres plataformas (`inventario/tiendas/`): los pedidos entran por `_aplicar` y el stock sale
por `_desfases`. Cada plataforma es un módulo que lee sus pedidos y variantes con el vocabulario de Tienda Nube y fija el
stock. Las tablas pasan a `tienda`, `tienda_variante` y `tienda_pedido`, con la plataforma en cada fila.

- Mercado Libre y WooCommerce no mandan avisos: los pedidos se leen cada minuto.
- Mercado Libre: el permiso dura 6 horas y se renueva solo, con la fila bloqueada porque el refresh sirve una vez. Las
  publicaciones de Full cuentan como varios depósitos: su stock no se envía.
- WooCommerce: el dueño crea unas claves en su WordPress y las pega en Integraciones. No se usa la pantalla de
  autorización de WooCommerce: su enlace dice a qué comercio van las claves, y alguien podría mandarle el suyo al
  administrador de otra tienda. La dirección tiene que ser HTTPS y pública, y se revisa antes de cada llamada.
- La tienda WooCommerce es un servidor ajeno: cada llamada, cada respuesta y cada sincronización tienen un tope, y cada
  comercio ocupa un solo hilo de la API.
