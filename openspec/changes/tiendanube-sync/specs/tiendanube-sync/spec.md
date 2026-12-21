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
- **WHEN** el DUENIO abre la web o toca "Sincronizar ahora"
- **THEN** se registran sin duplicar los que ya estaban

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
El sistema SHALL enviar a la variante vinculada el stock resultante de cada movimiento, sin demorar ni impedir su registro si la tienda no responde, y SHALL corregir las diferencias en la sincronización siguiente.

#### Scenario: CP-20.5 Venta en el mostrador
- **GIVEN** `FA-220` vinculado con stock 8
- **WHEN** se venden 3 en el local
- **THEN** la variante queda en 5 en la tienda

#### Scenario: CP-20.5b Tienda caída
- **GIVEN** Tienda Nube sin responder
- **WHEN** se registra una venta en el local
- **THEN** la venta queda registrada, y la sincronización siguiente actualiza la variante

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
