## ADDED Requirements

### Requirement: Conexión de la tienda
El sistema SHALL permitir al DUENIO de un comercio PRO o superior conectar una tienda de Tienda Nube con su autorización, ver el estado y desconectarla, y SHALL guardar la credencial cifrada sin mostrarla nunca (HU-20, RF-21).

#### Scenario: CP-20.1 Conectar
- **GIVEN** un DUENIO con plan PRO
- **WHEN** autoriza la app en Tienda Nube y vuelve
- **THEN** ve la tienda conectada y cuántos productos quedaron vinculados

#### Scenario: CP-20.1b Autorización ajena o vencida
- **GIVEN** una vuelta de Tienda Nube con un estado alterado, vencido o de otro comercio
- **WHEN** la web la envía
- **THEN** la API responde 400 `VALIDACION` y no conecta nada

#### Scenario: CP-20.1d Tienda de otro comercio
- **GIVEN** una tienda conectada al comercio A
- **WHEN** el DUENIO del comercio B intenta conectarla
- **THEN** la API responde 409 `CONFLICTO` y nada cambia en A

#### Scenario: CP-20.1c Roles y plan
- **GIVEN** un EMPLEADO, un CONTADOR y un DUENIO con plan FREE
- **WHEN** intentan conectar una tienda
- **THEN** los dos primeros reciben 403 `SIN_PERMISO` y el tercero 402 `PLAN_REQUERIDO`

### Requirement: Vínculo por SKU
El sistema SHALL vincular cada producto activo con la variante cuyo SKU coincide con su código (RN-05), y SHALL informar los que están en un solo lado y los SKU repetidos, que no se vinculan.

#### Scenario: CP-20.2 Coincidencias y diferencias
- **GIVEN** los productos `FA-220` y `AM-1L`, y una tienda con los SKU `fa-220`, `ZZ-9` y dos variantes `AM-1L`
- **WHEN** se sincroniza
- **THEN** `FA-220` queda vinculado, `ZZ-9` figura sólo en la tienda y `AM-1L` figura como repetido sin vincular

### Requirement: Ventas desde pedidos pagados
El sistema SHALL registrar cada pedido pagado como ventas del canal Tienda Nube con el precio vendido, una sola vez aunque el aviso se repita, y SHALL registrar el pedido completo o ninguna de sus líneas.

#### Scenario: CP-20.3 Pedido pagado
- **GIVEN** `FA-220` vinculado con stock 10
- **WHEN** llega el aviso de un pedido pagado de 2 unidades a $ 3.500
- **THEN** hay una `VENTA` de 2 a 3500 con canal `TIENDANUBE` y el stock queda en 8

#### Scenario: CP-20.3b Aviso repetido
- **GIVEN** el pedido del escenario anterior
- **WHEN** el aviso llega otras dos veces, aun en paralelo
- **THEN** sigue habiendo una sola venta y el stock sigue en 8

#### Scenario: CP-20.3c Sin stock o sin vincular
- **GIVEN** un pedido pagado con una línea de 5 unidades de un producto con stock 3
- **WHEN** se procesa
- **THEN** no se registra ninguna de sus líneas, el pedido queda para revisar con el motivo, e Inicio lo avisa

#### Scenario: CP-20.3d Registrar después de corregir
- **GIVEN** ese pedido y un ajuste que deja el stock en 6
- **WHEN** el DUENIO toca "Registrar"
- **THEN** se registran sus ventas y sale de la lista

#### Scenario: CP-20.3e Avisos perdidos
- **GIVEN** pedidos pagados mientras la API no respondía
- **WHEN** corre la sincronización de cada 10 minutos o el DUENIO toca "Sincronizar ahora"
- **THEN** se registran sin duplicar los que ya estaban

#### Scenario: CP-20.3f Descuento del pedido
- **GIVEN** un pedido de $ 4.000 con $ 400 de descuento
- **WHEN** se registra
- **THEN** cada venta lleva su precio con el 10 % menos

#### Scenario: CP-20.3g Pedido editado
- **GIVEN** un pedido registrado de 1 unidad
- **WHEN** se edita a 3 en la tienda
- **THEN** la venta anterior queda anulada, hay una de 3 y el stock coincide

#### Scenario: CP-20.3h Pedidos anteriores a la conexión
- **GIVEN** un pedido pagado antes de conectar la tienda
- **WHEN** llega un aviso de ese pedido
- **THEN** no se registra ninguna venta

### Requirement: Anulación desde pedidos cancelados
El sistema SHALL anular las ventas de un pedido cancelado con ajustes inversos (RN-07).

#### Scenario: CP-20.4 Pedido cancelado
- **GIVEN** un pedido registrado
- **WHEN** se cancela en la tienda
- **THEN** sus ventas quedan anuladas y el stock vuelve

#### Scenario: CP-20.4b La cancelación llega primero
- **GIVEN** un pedido que nunca se registró
- **WHEN** llega la cancelación y después el aviso de pago
- **THEN** no se registra ninguna venta

### Requirement: Stock hacia la tienda
El sistema SHALL enviar a la variante vinculada el stock resultante de cada movimiento, menos lo pedido online que todavía no es una venta, sólo después de que el DUENIO lo active viendo las diferencias, sin demorar ni impedir su registro si la tienda no responde, y SHALL corregir las diferencias en la sincronización siguiente.

#### Scenario: CP-20.5 Venta en el mostrador
- **GIVEN** `FA-220` vinculado con stock 8
- **WHEN** se venden 3 en el local
- **THEN** la variante queda en 5 en la tienda

#### Scenario: CP-20.5b Tienda caída
- **GIVEN** Tienda Nube sin responder
- **WHEN** se registra una venta en el local
- **THEN** la venta queda registrada, y la sincronización siguiente actualiza la variante

#### Scenario: CP-20.5c Activación
- **GIVEN** una tienda recién conectada, con un stock distinto al local
- **WHEN** el DUENIO todavía no activó el envío
- **THEN** ve las diferencias y la tienda no cambia; al activarlo, queda con el stock local

### Requirement: Avisos auténticos, aislamiento y privacidad
El sistema SHALL aceptar avisos sólo con firma válida, SHALL aplicarlos únicamente al comercio dueño de la tienda (RNF-10) y SHALL NOT guardar datos de los compradores.

#### Scenario: CP-20.6 Firma inválida
- **WHEN** llega un aviso sin firma o con una firma incorrecta
- **THEN** la API responde 401 y no consulta ni registra nada

#### Scenario: CP-20.6b Dos comercios
- **GIVEN** los comercios A y B con sus tiendas y el mismo código `FA-220`
- **WHEN** llega un pedido de la tienda de A
- **THEN** sólo cambia el stock de A

#### Scenario: CP-20.6c Desinstalación
- **WHEN** la tienda desinstala la app o pide borrar sus datos
- **THEN** se eliminan la credencial y los vínculos, y las ventas ya registradas se conservan

#### Scenario: CP-20.6d Conexión rechazada
- **GIVEN** una tienda que revocó el acceso
- **WHEN** se sincroniza
- **THEN** la API responde 409, la web pide volver a conectar, y al hacerlo se registran los pedidos pagados mientras tanto
