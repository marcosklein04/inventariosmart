## 0. Antes de programar

- [ ] 0.1 (manual) Crear la cuenta de socio, la app y una tienda de prueba en Tienda Nube, y cargar las tres variables en Render y en `apps/api/.env`. Listo cuando: la app figura en el portal y las variables están cargadas, sin claves en el repositorio
- [ ] 0.2 Releer la documentación en `nuvemshop.dev` y probar en la tienda cuándo se descuenta el stock de un pedido sin pagar, si el SKU distingue mayúsculas y si hace falta homologar la app. Listo cuando: `design.md` tiene las tres respuestas
- [ ] 0.3 Registrar HU-20 y RF-21 en el backlog y la propuesta. Listo cuando: los dos códigos figuran ahí

## 1. Base

- [ ] 1.1 Migración con `canal` en `movimiento`. Listo cuando: el e2e de CP-10.11 pasa
- [ ] 1.2 Migración con las tres tablas, RLS y permisos de `app_api`. Listo cuando: el e2e de RLS las incluye y `verificar-respaldo.sh` pasa con ellas
- [ ] 1.3 ADR 0028 con D3 a D6. Listo cuando: está en `docs/adr`

## 2. API

- [ ] 2.1 Cliente HTTP con `User-Agent`, límite de 2 por segundo y reintento ante 429, detrás de una clase que los tests reemplazan. Listo cuando: su test unitario pasa
- [ ] 2.2 Cifrado del token y `state` firmado. Listo cuando: un test rechaza un valor alterado y uno vencido
- [ ] 2.3 Conectar, estado y desconectar. Listo cuando: pasan CP-20.1 a CP-20.1c
- [ ] 2.4 Vínculo por SKU. Listo cuando: pasa CP-20.2
- [ ] 2.5 `procesarPedido` y webhook con firma. Listo cuando: pasan CP-20.3 a CP-20.4b y CP-20.6 a CP-20.6c
- [ ] 2.6 Envío de stock. Listo cuando: pasan CP-20.5 y CP-20.5b
- [ ] 2.7 `pnpm openapi`. Listo cuando: el contrato y el cliente están al día

## 3. Web

- [ ] 3.1 Página "Integraciones": conectar, vínculos, pedidos para revisar y "Sincronizar ahora". Listo cuando: se recorre completa contra la tienda de prueba
- [ ] 3.2 Canal en el historial de movimientos y en su Excel, y aviso en Inicio. Listo cuando: una venta online se distingue de una del local

## 4. Cierre

- [ ] 4.1 Runbook para crear la app y rotar sus claves, `CAPACIDADES.md` y arquitectura. Listo cuando: los documentos reflejan lo construido
- [ ] 4.2 Prueba real: comprar, cancelar y vender en el local con la tienda de prueba. Listo cuando: los dos stocks coinciden después de cada paso
- [ ] 4.3 (manual) Trello y estado del backlog. Listo cuando: los dos lo reflejan
