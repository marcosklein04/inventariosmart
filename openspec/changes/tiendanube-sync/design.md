## Context

Datos de la documentación oficial (versión 2026-11, la estable, leída el 21/12/2026 en `nuvemshop.dev`).

| Tema | Dato |
| --- | --- |
| Autorización | OAuth con `code` de 5 minutos. El token no vence; se invalida al pedir otro o al desinstalar |
| Llamadas | `https://api.tiendanube.com/2026-11/{store_id}`, `Authorization: Bearer` y `User-Agent` obligatorio |
| Límite | Ráfagas de 40 y 2 por segundo, por tienda y app; al pasarse, 429 |
| Webhooks | Mandan sólo el id del pedido. Firma HMAC-SHA256 del cuerpo en `x-linkedstore-hmac-sha256`. Hay que responder en 3 s |
| Reintentos | Enseguida, a los 5, 10 y 15 minutos y después espaciados hasta 48 horas; pueden llegar repetidos y desordenados |
| Pedidos | `GET /orders` filtra por `updated_at_min`; `payment_status: paid`; `status: cancelled` |
| Stock | `PATCH /products/stock-price` fija hasta 50 variantes por llamada con `inventory_levels`; con más de un depósito hay que indicar cuál |
| Privacidad | Tres webhooks obligatorios: `store/redact`, `customers/redact` y `customers/data_request` |

Del lado propio:

- el stock nunca queda negativo (control en la base, ADR 0006);
- todo movimiento lleva un usuario;
- la `Idempotency-Key` es única por comercio;
- la API en Render Free se duerme sin tráfico, y un cron no corre mientras duerme.

## Goals / Non-Goals

**Goals:** que ninguna venta online pagada se pierda sin aviso, que ninguna se registre dos veces y que el stock de la tienda siga al de InventarioSmart.

**Non-Goals:** sincronización en tiempo real garantizada, y reservar stock por pedidos sin pagar.

## Decisions

### D1. Tablas (todas con `comercio_id` y RLS forzada)

- **`tienda_nube`:** `store_id` único, token cifrado, usuario que conectó, `sincronizado_hasta` y fecha de baja.
- **`tienda_nube_variante`:** `producto_id`, `product_id`, `variant_id` y el último stock enviado. Un producto se vincula con una sola variante.
- **`tienda_nube_pedido`:** `order_id` único por comercio, número, estado (`REGISTRADO`, `REVISAR`, `ANULADO`), motivo y las líneas (variante, SKU, cantidad y precio). Sin datos del comprador.

En `movimiento` se agrega `canal` (`LOCAL` por defecto). `costo_unitario` y `alicuota_iva` ya se guardan en cada venta desde el 21/12/2026 (CP-10.10).

### D2. Conexión

`state` firmado con HMAC, con el comercio y un vencimiento de 10 minutos, para que nadie conecte su tienda a un comercio ajeno. Permisos pedidos: `read_orders` y `write_products`. **No se pide `read_customers`**, así los datos del comprador no llegan.

El token se cifra con AES-256-GCM (`node:crypto`) y la clave `TIENDANUBE_TOKEN_KEY`. Nunca va a los logs ni a una respuesta.

### D3. Un solo camino para los pedidos

`procesarPedido(orderId)` lee el pedido en Tienda Nube y lo aplica. Lo llaman el webhook, la recuperación y el botón "Registrar". No confía en el contenido del aviso, sólo en su firma.

- **Todo o nada:** las ventas de un pedido se registran en una transacción. Si una línea no se puede, el pedido entero queda en `REVISAR`.
- **Sin duplicados:** la clave es `tn:{order_id}:{line_id}`, y la fila del pedido se bloquea mientras se procesa.
- **Precio:** el de la línea menos la parte proporcional del descuento del pedido. El envío no cuenta como venta.
- **Usuario:** quien conectó la tienda.
- **Cancelado:** anula las ventas registradas. Si nunca se registró, sólo queda marcado, aunque el aviso de cancelación llegue antes que el de pago.

### D4. Sobreventa

La venta online ya ocurrió, así que rechazarla en silencio la perdería; permitir stock negativo rompería ADR 0006. Por eso queda en `REVISAR` con un aviso visible en Inicio. El dueño ajusta el stock y la registra, o la cancela en la tienda.

### D5. Avisos perdidos

Tienda Nube reintenta hasta 48 horas. Además, cada 10 minutos y con "Sincronizar ahora" se piden los pedidos con `updated_at_min`, menos un margen de 10 minutos. En un servidor que se duerme (Render Free) esa vuelta corre sólo mientras está despierto.

### D6. Envío de stock

Cada 15 segundos se compara, en la base, el stock que corresponde con el último leído o enviado, y se manda el **valor absoluto** de lo que difiere. No depende de quién cambió el stock (ventas, recepciones, importaciones), junta varias ventas seguidas en un envío y no frena el mostrador. Si falla, la diferencia sigue ahí y se reintenta a los 5 minutos.

- **Lo que se manda** es el stock local menos lo pedido online que todavía no es una venta (sin pagar o para revisar).
- **Empieza apagado:** conectar no toca la tienda. El dueño ve las diferencias y lo activa; si no, un comercio con el stock sin cargar vaciaría su tienda.

### D7. Endpoints

| Método y ruta | Rol | Plan |
| --- | --- | --- |
| `GET /api/v1/integrations/tiendanube` (estado y vínculos) | DUENIO | PRO |
| `POST /api/v1/integrations/tiendanube/connect` (devuelve la URL) | DUENIO | PRO |
| `POST /api/v1/integrations/tiendanube/callback` (`code` y `state`) | DUENIO | PRO |
| `POST /api/v1/integrations/tiendanube/sync` | DUENIO | PRO |
| `DELETE /api/v1/integrations/tiendanube` | DUENIO | — |
| `POST /api/v1/integrations/tiendanube/stock` (activa el envío) | DUENIO | PRO |
| `POST /api/v1/integrations/tiendanube/orders/:id/register` | DUENIO | PRO |
| `POST /api/v1/integrations/tiendanube/webhook` | público, con firma | — |

El webhook valida la firma sobre el cuerpo crudo (`rawBody`) con comparación en tiempo constante; sin firma válida responde 401. También atiende `app/uninstalled` y los tres de privacidad: `store/redact` borra la conexión y los vínculos.

Desconectar no pide plan: quien baja a FREE tiene que poder cortar el acceso.

## Risks / Trade-offs

- **[Pedidos sin pagar]** La documentación no dice en qué momento Tienda Nube descuenta su stock. → Se resta lo pedido y no registrado del valor enviado, que es correcto en los dos casos.
- **[SKU]** No está documentado si distingue mayúsculas ni qué pasa con los repetidos. → Se traen las variantes y se compara acá con `normalizarCodigo`; un SKU repetido no se vincula.
- **[Homologación]** Resuelto: con el enlace de instalación la puede usar cualquier tienda; la revisión sólo hace falta para publicarla en la tienda de aplicaciones.
- **[Bajas atrasadas]** El aviso de desinstalación puede llegar después de reconectar. → Antes de borrar se comprueba que el acceso ya no funcione.
- **[Privacidad]** Alcanza con no guardar datos del comprador, pero los webhooks obligatorios tienen que responder igual.

## Decidido el 21/12/2026

- Cada venta guarda desde ahora su costo y su alícuota; la rentabilidad sigue con el costo vigente. Se implementó antes que el resto porque el dato no se puede reconstruir.
- La integración es del plan PRO.
