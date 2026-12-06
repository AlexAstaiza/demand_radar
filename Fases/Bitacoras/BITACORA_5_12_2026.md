# demand_radar: bitácora del 5 de diciembre de 2026

Continúa `BITACORA_4_12_2026.md`. El detalle técnico de la fase está en `Fases/FASE_2_AVANCE.md`.

## Índice

- [Objetivo](#objetivo)
- [Qué se hizo](#qué-se-hizo)
- [Decisiones del día](#decisiones-del-día)
- [Resultados del día](#resultados-del-día)
- [Problemas del día](#problemas-del-día)
- [Sin verificar al cierre del día](#sin-verificar-al-cierre-del-día)
- [Pendientes](#pendientes)

## Objetivo

Recuperar la captura que no corrió por el PC apagado y valorar si el proyecto puede dar una ventaja competitiva, antes de empezar YouTube.

## Qué se hizo

1. **Pregunta de fondo: ¿esto da ventaja competitiva a un vendedor de perfumes en redes?** Respuesta de trabajo: puede dar ventaja, pero hoy no está demostrada, y con solo Trends no se apostaría por ello.
   - A favor (opinión, no hecho comprobado): combinar fuentes (Trends, YouTube, TikTok), los datos propios (historial de precios del mayorista y ventas, que nadie más tiene) y la disciplina de una regla constante frente a comprar por intuición.
   - En contra: con nombre exacto Trends dio señal en 7 de 37 perfumes; si todos ven las mismas listas del mayorista la tendencia se vuelve obvia para todos a la vez; si el mayorista se queda sin stock, detectar antes no sirve; si solo 3 o 4 perfumes tienen señal, una lista a ojo puede ser igual de buena.
   - Forma de comprobarlo: durante 4 a 8 semanas guardar la lista de "emergentes" que saque el sistema y compararla con lo que de verdad subió (ventas propias o grupo del mayorista) y con lo que se habría comprado sin el sistema.
2. **Corrida 8 a mano** (`python -m ingestion.trends_fetcher`), porque según el dueño el PC no estaba prendido a la hora de cron. Terminó **`ok`** con **179 filas** nuevas. Los 10 grupos se descargaron y **no apareció ningún 429** en la pantalla. Cada grupo descartó 1 fila parcial por perfume (4 por grupo de 4, y 1 en el grupo 10). El grupo 4 pasó (20 filas).
3. Se acordó actualizar `ARQUITECTURA.md`, `PENDIENTES.md` y `Fases/FASE_2_AVANCE.md`. Quedan pendientes de revisar contra las versiones actuales del repositorio (ver Pendientes).

## Decisiones del día

- Cuando el PC no está prendido a la hora de cron, se corre la captura a mano al volver a prenderlo. No se cambió nada de cron ni del código.
- La siguiente fuente a construir sigue siendo **YouTube**. Falta decidir qué medir (videos nuevos por perfume en 7 días, o también vistas).
- Propuesta para comprobar la ventaja competitiva (guardar la lista de emergentes 4 a 8 semanas y compararla): anotada como pendiente, sin fecha de inicio.
- No se cambió el esquema (v5.2) ni el código de `trends_fetcher.py`.

## Resultados del día

| Qué | Dato |
|---|---|
| Corrida 8 (manual) | `ok`, 179 filas, 10 grupos |
| Grupos con 429 en pantalla | 0 |
| Filas por grupo | 42, 22, 13, 20, 29, 8, 7, 11, 26, 1 (suman 179) |
| Filas parciales descartadas | 4 por grupo de 4; 1 en el grupo 10 |

**Lectura:**
- En las 4 corridas completas con registro de 429 en pantalla o log (4, 6, 7 y 8), Google frenó en 5, 5, 2 y 0 grupos de 10. Muestra pequeña. Una explicación posible, que no está comprobada, es que influye la hora a la que se corre o el espacio entre corridas.
- Una vez más la captura programada no corrió y hubo que recuperarla a mano: el método actual depende de que el PC esté prendido.

## Problemas del día

- Cron no corrió por el PC apagado (según el dueño) y se recuperó a mano con la corrida 8.
- El script `trends_fetcher.py` sigue sin escribir en `logs/trends.log` cuando se corre a mano; el estado queda solo en `scrape_runs` y en la pantalla.

## Sin verificar al cierre del día

- Las corridas 7 y 8 no se confirmaron con la consulta de `scrape_runs` (se esperan 10 crudos y 153 y 179 señales). Solo se vio el resumen que imprime el script.
- No se comprobó si cron generó alguna corrida entre la 6 y la 7, ni si hubo otra después de la 8.
- No se separaron las filas de la corrida 8 entre días nuevos y correcciones de Google. El grupo 1 insertó 42, más que los demás, y no se analizó por qué.
- Que los 0 casos de 429 se deban a la hora o al espaciado entre corridas.
- La respuesta sobre ventaja competitiva se basa en lo que contó el dueño y en las 8 corridas de Trends. No se buscó en la web qué usan hoy los vendedores de perfumes en Colombia ni se vieron las ventas.
- Los plazos de 4 a 8 semanas para comprobar la ventaja son una estimación, no una medición.

## Pendientes

### Para mañana
1. Confirmar las corridas 7 y 8 con la consulta de `scrape_runs` (10 crudos y 153 y 179 señales, y ver si cron produjo alguna).
2. **YouTube:** decidir qué medir, crear el proyecto y la clave de la API en Google Cloud (la clave va en el `.env`, no se pega en el chat) y confirmar la cuota real.
3. Subir `ARQUITECTURA.md`, `PENDIENTES.md` y la versión actual de `Fases/FASE_2_AVANCE.md` para actualizarlos. Cambios previstos: ancla `lociones`, fecha a medianoche de Bogotá, sin `tzs`, sin "perfume vigilado", cron a las 21:00, `cargar_catalogo.sql` fuera del repositorio, corridas 5 a 8, corrida 3 sin explicar, comparación con la web, hipótesis de la ventana de 12 meses y de ceros diarios, y la decisión de recuperar a mano las capturas perdidas.

### Para cerrar la Fase 2
1. Cada noche después de las 21:30: consulta de `scrape_runs` y anotar cuántos grupos fallan.
2. Comparar 1 o 2 perfumes más con la web (por ejemplo `burberry her` y `ariana grande cloud`, con su grupo completo + `lociones`).
3. Prueba de la ventana de 12 meses con un script aparte que no escriba en `signals`.
4. Medir el tamaño de las correcciones de Google.
5. Dejar correr 7 días y revisar corridas, días con dato por perfume y versiones nuevas.
6. Decidir: seguir con `trendspy`, subir `request_delay` a 4,0 y la pausa entre grupos, probar nombres más cortos o ventana de 12 meses, pagar un servicio, o dar más peso a Reddit y YouTube.
7. Escribir el informe de cierre de la Fase 2.

### Seguridad y mantenimiento
- Buscar contraseñas con valor literal en los archivos guardados y revisar `core/config.py` línea 10 sin imprimir claves.
- Confirmar en GitHub (Settings) la visibilidad del repositorio, y que el `git push` del 4 de diciembre subió bien.
- Dejar una versión de `cargar_catalogo.sql` sin precios para quien clone el repositorio, y decidir dónde se guarda el original (`datos_privados/`).
- Probar la restauración del respaldo en una base de prueba, hacer un respaldo nuevo y considerar una copia fuera del PC.
- Revisar qué fue la corrida 3 de `scrape_runs`.
- Evaluar cómo evitar capturas perdidas por PC apagado o suspendido (otra hora, evitar suspensión, o `anacron`). Sin decidir. Ya ocurrió varias veces.
- Ordenar los `import` de `trends_fetcher.py` (después de la semana de evaluación).
- Recuperar y correr los archivos de `tests/`; decidir si rotar `logs/trends.log`.
- Explicar (o dejar como duda abierta) el cambio de `lattafa asad` entre capturas.

### Negocio
- Hoja de precios del mayorista a partir de las fotos del grupo de WhatsApp, guardada en `datos_privados/`. Comprobar que las fotos se descarguen en el teléfono.
- Registrar ventas e inventario cuando se compre el primer lote.
- Preguntar a 5 o 10 vendedores si pagarían antes de pensar en una app.
- Guardar la lista de "emergentes" del sistema durante 4 a 8 semanas para compararla con lo que de verdad subió (propuesta, sin iniciar).
- Semrush y Ahrefs a mano, con los perfumes en tendencia (prueba de 3 perfumes).

### Ideas de producto por decidir
- App para minoristas y para mayoristas (requiere tipo de cliente y otra lógica de recomendación).
- Decants con control de los ml que quedan del frasco abierto (requiere inventario en ml).

### Riesgos abiertos
- Cron no corre con el PC apagado o suspendido (la siguiente corrida recupera los valores, pero se pierde el `collected_at`).
- Google frena (429) de forma irregular; un grupo puede quedar sin datos una noche.
- Con ventana de 90 días y nombre exacto, la señal diaria puede estar subestimada.
- El ancla `lociones` puede caer a cero algunos días o subir en diciembre.
- La ventaja competitiva del proyecto no está demostrada; hoy solo 7 de 37 perfumes tienen señal usable en Trends.
- Los precios del mayorista siguen en el historial público de git (decisión aceptada por el dueño); consultar con el abogado.
- Respaldo solo en el PC.

### Más adelante
- Reddit (solo si se resuelve el tema comercial), TikTok (tras revisar con el abogado), captura de precios del mayorista con historial, etapas de tendencia, similares, verificador de descuentos, modelo solo si supera la regla simple, y la app.
- Considerar Claude Pro (subagentes de Claude Code) cuando empiece YouTube o Reddit.
- Legal (abogado): "similar a [marca]", precios de terceros (incluido lo que ya está en el historial), datos personales, términos de uso del scraping, "decant de [marca]", uso de las fotos de precios del grupo de WhatsApp, datos de Semrush o Ahrefs en un producto para terceros, y condiciones comerciales de Reddit.
