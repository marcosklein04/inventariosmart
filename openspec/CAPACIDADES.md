# Mapa de capacidades OpenSpec ↔ Backlog

Cada change de OpenSpec crea o modifica specs en `openspec/specs/<capability>/spec.md`.
Los nombres de capacidad se fijan acá para que todos los changes usen el mismo path
y la trazabilidad HU → spec → CP sea directa. Formato: kebab-case, plano (sin dominios).

| Capacidad (path)        | HU    | RF            | Fase | Change (orden y fecha del commit) |
|-------------------------|-------|---------------|------|----------------------------------|
| (sin spec, tooling)     | —     | —             | 0    | 1 · `sprint0-esqueleto` (skip_specs) |
| `auth-tenancy`          | HU-11 | RF-11         | 1    | 2 · `auth-tenancy`               |
| `user-roles`            | HU-11 | RF-11         | 1    | 2 · `auth-tenancy` (misma change) |
| `product-catalog`       | HU-01 | RF-01, RF-02  | 1    | 3 · `product-catalog` (10/09/2026) |
| `stock-movements`       | HU-10 | RF-13, RF-02  | 1    | 4 · `stock-movements` (22/09/2026) |
| `suppliers-price-lists` | HU-02 | RF-03         | 1    | 5 · `suppliers-price-lists` (22/09/2026) |
| `operating-expenses`    | HU-13 | RF-14         | 1    | 6 · `operating-expenses` (22/09/2026) |
| `profitability`         | HU-03 | RF-04         | 1    | 7 · `profitability-engine` (23/09/2026) |
| `financial-dashboard`   | HU-04 | RF-05         | 1    | 8 · `financial-dashboard` (23/09/2026) |
| `excel-import`          | HU-05 | RF-08         | 1    | 9 · `excel-import-onboarding` (23/09/2026) |
| `mobile-app`            | —     | RNF-06        | 1    | 10 · `mobile-mvp` (23/09/2026; app Android sobre las specs existentes) |
| `restock-alerts`        | HU-06 | RF-06         | 2    | 11 · `restock-alerts` (23/09/2026) |
| `purchase-orders`       | HU-07 | RF-07         | 2    | 12 · `purchase-orders-copilot` (24/09/2026) |
| (sin spec, web UI)      | —     | RNF-01, RNF-08 | 2    | 13 · `web-visual-polish` (24/09/2026, skip_specs) |
| `weekly-reports`        | HU-09 | RF-09         | 2    | 14 · `weekly-reports` (24/09/2026) |
| `inflation-insights`    | HU-15 | RF-16, RNF-08 | 2    | 15 · `inflation-insights` (28/09/2026) |
| `purchase-orders`, `suppliers-price-lists` | HU-16 | RF-17 | 2 | 16 · `purchase-orders-whatsapp` (28/09/2026; modifica las dos capacidades) |
| `bulk-repricing`        | HU-17 | RF-18         | 2    | 17 · `bulk-repricing` (28/09/2026; suma un origen a `inflation-insights`) |
| `supplier-comparison`   | HU-12 | RF-12         | 2    | 18 · `supplier-comparison` (28/09/2026) |
| `ai-assistant`          | HU-08 | RF-10         | 3    | 19 · `ai-assistant` (28/09/2026) |
| `subscription-plans`    | HU-14 | RF-15         | 3    | 20 · `subscription-plans` (29/09/2026) |
| `ai-assistant`          | HU-08 | RF-10         | 3    | 21 · `assistant-top-sellers` (01/10/2026; ajuste: consulta de más vendidos) |
| `stockout-losses`       | HU-18 | RF-19         | 2    | 22 · `stockout-losses` (01/10/2026; modifica `financial-dashboard` y `subscription-plans`) |
| `dead-stock`            | HU-19 | RF-20         | 2    | 23 · `dead-stock` (01/10/2026; modifica `financial-dashboard` y `subscription-plans`) |
| (sin spec, web UI)      | —     | RNF-01, RNF-08 | 2    | 24 · `web-redesign` (02/10/2026, skip_specs; paleta ámbar y navegación lateral) |
| (sin spec, web UI)      | —     | RNF-01, RNF-08 | 2    | 25 · `landing-comparison` (02/10/2026, skip_specs; "Antes y después" en la portada) |
| (sin spec, web UI)      | —     | RNF-01         | 2    | 26 · `landing-motion` (02/10/2026, skip_specs; Motion en portada, login y registro) |
| `ai-assistant`          | HU-08 | RF-10         | 3    | 27 · `assistant-stock-insights` (02/10/2026; ajuste: pérdidas por falta de stock y stock parado) |
| `mobile-app`            | —     | RNF-01, RNF-08 | 2    | 28 · `mobile-redesign` (02/10/2026; paleta ámbar, tema claro y oscuro y pestaña "Más") |
| `mobile-app`            | HU-06, HU-18, HU-19 | RF-06, RF-19, RF-20 | 2 | 29 · `mobile-stock-insights` (02/10/2026; alertas, falta de stock y stock parado en el celular) |
| `mobile-app`            | HU-08 | RF-10         | 3    | 30 · `mobile-assistant` (02/10/2026; asistente con IA e historial en el celular) |
| (sin spec, web y mobile UI) | —  | RNF-01, RNF-08 | 2   | 31 · `app-animations` (06/10/2026, skip_specs; animaciones de estados vacíos y onboarding con HyperFrames y Remotion) |
| `mobile-app`            | HU-07, HU-16 | RF-07, RF-17 | 2  | 32 · `mobile-orders` (07/10/2026; órdenes de compra y WhatsApp en el celular) |
| (sin spec, web UI)      | —     | RNF-01, RNF-08 | 2  | 33 · `landing-3d` (16/10/2026, skip_specs; escenas 3D con three.js en la portada y "Hecho para Argentina") |
| (sin spec, infraestructura) | — | RNF-09         | —  | 34 · `database-backups` (05/11/2026, skip_specs; respaldo diario cifrado en GitHub Actions, verificado al restaurar, y runbook de recuperación) |
| `excel-export`              | —  | —              | CP-EX.1 a CP-EX.4 | 35 · sin change (21/12/2026; descarga en .xlsx del inventario, los movimientos y la rentabilidad) |
| `tiendanube-sync`           | HU-20 (propuesta) | RF-21 (propuesto) | CP-20.x | 36 · `tiendanube-sync` (21/12/2026; implementada, falta la prueba con una tienda real; suma el canal a `stock-movements`) |
| `purchase-orders`, `stock-movements`, `restock-alerts`, `user-roles` | HU-06, HU-07, HU-10, HU-11 | — | CP-07.7, CP-10.12, CP-06.5f, CP-11.7c | 37 · sin change (21/12/2026; recepción de órdenes, venta de varios productos y arreglos) |

## Reglas de uso

- Un change por historia de usuario, salvo HU-11 que abre dos capacidades (identidad y roles).
- Los criterios de aceptación de la HU se convierten uno a uno en escenarios; el nombre del
  escenario lleva el código del caso de prueba (`CP-11.3`), así la matriz de trazabilidad
  §5.3 de la Propuesta se completa sola.
- Las reglas RN-xx se citan en el texto del requisito, nunca se reescriben con otro número.
- No escribir specs por adelantado para Fases 2 y 3: OpenSpec recomienda especificar sólo
  lo que se va a construir. Las tablas previstas en el DER se crean en el change de
  `stock-movements` y `suppliers-price-lists` sin spec propio (son detalle de diseño).
