---
# gstack: design-md-format=spec
name: Demeter
description: Ticket de balanza y plano de mensura; impreso, medido y sereno, para que el productor confíe en el número.
colors:
  ground: "#EEF1EC"
  surface: "#FFFFFF"
  text: "#15241B"
  text-muted: "#4C5A51"
  line: "#C9D1C8"
  primary: "#1F5C3A"
  primary-hover: "#174A2E"
  on-primary: "#FFFFFF"
  plat-ground: "#F7F8F5"
  hatch: "#B9C2B8"
  treatment-control: "#F1EFE6"
  treatment-control-stripe: "#CFCBB9"
  treatment-dose-light: "#93C46E"
  treatment-dose-mid: "#5E9C48"
  treatment-dose-dark: "#3C7A36"
  treatment-dose-darkest: "#2F6630"
  treatment-product-a: "#1F7373"
  treatment-product-b: "#5B3A7A"
  treatment-product-c: "#9A6416"
  verdict-good: "#1E7A3C"
  verdict-amber: "#F2B233"
  on-amber: "#2A1A00"
  verdict-bad: "#B42318"
  verdict-neutral: "#5E6B63"
  verdict-blocked: "#2B2B2B"
  alert-error-bg: "#FBE4E1"
  alert-error-text: "#6E1610"
  alert-warn-bg: "#FCE9C0"
  alert-info-bg: "#E0EAF5"
  alert-info-text: "#1F4A7A"
  chip-user-bg: "#E1EDE4"
  chip-user-text: "#1F4D30"
  focus: "#F2B233"
typography:
  display:
    fontFamily: Archivo
    fontWeight: 800
    fontStretch: 125%
    fontSize: clamp(1.5rem, 1.1rem + 1.2vw, 2rem)
    lineHeight: 1.12
    letterSpacing: -0.01em
  numeric:
    fontFamily: Archivo
    fontWeight: 800
    fontStretch: 110%
    fontSize: 1.75rem
    fontFeature: tnum
  label:
    fontFamily: Archivo
    fontWeight: 600
    fontStretch: 75%
    fontSize: 1rem
    letterSpacing: 0.06em
    textTransform: uppercase
  body:
    fontFamily: Atkinson Hyperlegible Next
    fontWeight: 400
    fontSize: 1rem
    lineHeight: 1.5
  mono:
    fontFamily: JetBrains Mono
    fontSize: 0.9375rem
rounded:
  sm: 4px
  md: 6px
  lg: 8px
  full: 9999px
spacing:
  xs: 4px
  sm: 8px
  md: 16px
  lg: 24px
  xl: 32px
  2xl: 48px
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.on-primary}"
    rounded: "{rounded.md}"
    minHeight: 44px
  button-primary-hover:
    backgroundColor: "{colors.primary-hover}"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    borderColor: "{colors.text}"
    rounded: "{rounded.md}"
    minHeight: 44px
  input:
    borderColor: "{colors.text-muted}"
    rounded: "{rounded.sm}"
    minHeight: 44px
  input-inferred:
    borderColor: "{colors.verdict-amber}"
  panel:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.lg}"
  ticket:
    backgroundColor: "{colors.ground}"
    rounded: "{rounded.sm}"
---

# Demeter

## Overview

**Creative North Star:** un ticket de balanza sobre un plano de mensura. El ticket de acopio es el número en el que el productor ya confía sin discutir; el plano del agrimensor es cómo se dibuja un campo en serio. Demeter toma la forma de los dos para que "acá el número es de verdad" se sienta antes de leerse.

**Product context:** app web en español rioplatense para productores y asesores que diseñan, simulan y analizan ensayos en franjas (DBCA). Tres pasos: Ensayo → Diseño → Informe. Pares: SSEA de Cornell (franja única + PDF), GeoPard (diseño para técnicos), FieldView/Granular (mapas sin certeza visible).

**Mode per surface:** Ensayo = Operate (cargar y confirmar datos). Diseño = Operate (revisar franjas, errores y advertencias). Informe = Read (un titular, un veredicto, la prueba).

**Reference sites:** https://cals.cornell.edu/news/2026/01/unlocking-farm-research-ssea-tool-makes-farm-research-accessible · https://docs.geopard.tech/geopard-tutorials/product-tour-web-app/on-farm-trials-design-and-creation

**Key characteristics:**
- El número grande, ancho y tabular es lo primero que se ve; el intervalo está dibujado al lado, no escondido.
- El veredicto es un sello entintado con palabra, nunca un color solo.
- El lote se ve sobre la imagen satelital (Esri World Imagery), con perímetro en blanco, norte y escala en metros. Selector "Satélite | Plano": sin internet pasa solo al plano (perímetro en tinta sobre fondo claro) y lo avisa.
- La comparación "una franja vs bloques" se lee como un ticket con renglones y puntos guía.
- Sin tarjetas apiladas, sin sombras de adorno, sin degradés.

## Colors

**Strategy:** Restrained. Neutros verde-gris, un verde de marca para la acción principal, y el color fuerte reservado para dos cosas: los tratamientos en el mapa y el veredicto.

**Light or dark:** claro. Se usa de día, en la oficina del campo y en el celular al sol. Un modo oscuro no está en el alcance del hackatón; si se agrega, sube la luminosidad de marca y veredictos (marca `#5FB07E`) en lugar de invertir.

- `ground` es el fondo de página y de los tickets; `surface` es el panel y el formulario. La jerarquía se arma con estos dos y con `line`, no con sombras.
- `primary` solo en botones principales, paso activo del stepper y la marca. Un solo botón `primary` por pantalla.
- **Tratamientos.** Dosis (N, densidad, cualquier ensayo con orden): escala verde de claro a oscuro según la dosis. Con 1 dosis tratada: `dark`. Con 2: `light`, `dark`. Con 3: `light`, `mid`, `dark`. Con 4: `light`, `mid`, `dark`, `darkest`. Etiquetas en `text` sobre `light` y `mid`, en blanco sobre `dark` y `darkest`. El testigo es siempre `treatment-control` con rayado a 45° en `treatment-control-stripe`: sin tratamiento = sin color. Productos sin orden (híbridos, fungicidas): `treatment-product-a..c`, para no sugerir un orden que no existe.
- **Veredicto (6 estados del SPEC):** Conviene `verdict-good`; No paga y Poca seguridad `verdict-amber` con texto `on-amber`; Sin evidencia `verdict-bad`; F no significativa contorno `verdict-neutral`; Bloqueado relleno `verdict-blocked` con texto blanco. Siempre con la palabra.
- Como las franjas también son verdes, el verde del veredicto aparece solo en el sello, el número del titular y la barra del IC; nunca como fondo de área.
- Cabeceras y exclusiones: cuadriculado en `hatch` sobre `plat-ground`, para no confundirse con el rayado simple del testigo.
- Chips de origen: `user` = verde claro "Lo cargaste vos"; `file` = azul claro "Del archivo"; `inferred` = ámbar "Sugerido, revisar" con borde ámbar en el campo.

## Typography

El mundo de origen son los impresos del campo: tickets de balanza, bolsas de semilla, calcos de maquinaria. Archivo cubre todos los números y títulos en dos anchos; el cuerpo es Atkinson Hyperlegible Next, diseñada para leerse con poca visión, lo que sirve al sol.

- **Display** (Archivo 125%, 800): titular del informe, número grande, títulos de pantalla. Máximo 2rem en app; nunca más de una línea de display por bloque.
- **Numeric** (Archivo 110%, 800, `tnum`): KPIs (margen, probabilidad). Todo número que se compara en columna lleva `font-variant-numeric: tabular-nums`.
- **Label** (Archivo 75%, 600, mayúsculas): encabezados de sección del panel, etiquetas de franja ("T2"), nombres de bloque.
- **Body** (Atkinson Hyperlegible Next 400/700): todo texto corrido, formularios, avisos.
- **Mono** (JetBrains Mono): solo semilla, coordenadas, fórmula del modelo en el detalle técnico.
- Mínimo 16px para texto. Excepción única: etiquetas dentro del SVG del mapa y de la recta del IC, mínimo 14px en negrita, porque duplican información que está en la leyenda o en el texto.
- **Carga:** las tres familias se alojan en `frontend/vendor/fonts/` (woff2, licencia OFL incluida), igual que Leaflet: la demo no depende de internet. Archivo variable (wght 100–900, wdth 62–125), Atkinson Hyperlegible Next variable (wght 200–800), JetBrains Mono 400/600. Verificado en el navegador: Archivo y Atkinson traen cifras tabulares (`tnum`).

## Layout

- **Desktop (1366 y 1920):** encabezado de 64px (marca + stepper). Debajo, dos columnas 50/50: mapa a la izquierda, panel a la derecha con padding 24/32px. En 1920 el panel tiene ancho máximo de 720px y el mapa toma el resto.
- **Celular (390):** Ensayo = mapa a pantalla completa con botón "Formulario" que abre una hoja inferior. Diseño e Informe = mapa arriba (380px) y panel abajo. En el stepper solo se ve el texto del paso activo.
- En 1366×768 el titular, la barra del IC, los KPIs y el ticket "Por qué importan los bloques" entran sin scroll.
- Ritmo: 20px entre bloques del panel, 8px dentro de un bloque, 48px entre secciones de una página larga. Base 4px.
- Ruptura de grilla intencional: solo el sello del veredicto.

## Elevation & Depth

Plano. La profundidad se da con fondo (`ground` vs `surface`) y líneas de 1px en `line`. Elementos flotantes sobre el mapa (leyenda, interruptor, hoja inferior en celular) usan `surface` con borde `line` y, si hace falta, sombra `0 2px 8px rgba(21,36,27,.12)`. Sin brillos ni halos.

## Shapes

Radios chicos y técnicos: 4px campos y ticket, 6px botones, avisos y controles del mapa, 8px contenedores de pantalla. `full` solo para los números del stepper. Un elemento anidado usa radio = radio externo − separación.

## Components

- **Stepper:** 3 pasos numerados. Activo: círculo relleno `primary`, texto en negrita, subrayado de 3px. Hechos: texto `text`. Pendientes: `text-muted`. Navegable con teclado.
- **Sello de veredicto:** Archivo 125% 800 en mayúsculas, borde de 3px + contorno de 1,5px a 3px de distancia, rotado −3°. Aparece con escala 1,15→1 en 250ms, después de que se dibuja la barra del IC. Con `prefers-reduced-motion`, sin animación.
- **Titular:** "{tratamiento} rindió **+X kg/ha** más que el testigo" en display; abajo, en cuerpo, el IC 95% en palabras. Los textos salen del JSON del informe según los 6 estados del SPEC.
- **Barra del IC:** recta horizontal con 0 = testigo marcado, marca punteada de break-even ("paga el insumo"), barra gruesa del IC en el color del veredicto y círculo blanco en el estimado.
- **KPIs:** dos columnas separadas por una línea, sin tarjetas: margen y probabilidad.
- **Ticket "Por qué importan los bloques":** fondo `ground`, renglones con puntos guía. La franja única va tachada en `verdict-bad`; la fila de bloques lleva línea superior y número más grande; "Efecto real (simulado)" en `text-muted`.
- **Desplegables:** "Limpieza" y "Detalle técnico para el asesor" como `<details>` separados por líneas. El resumen de limpieza nombra la regla usada.
- **Avisos:** fondo tenue + etiqueta en Archivo angosto ("BLOQUEA", "ADVIERTE", "INFO") + texto. Los de error usan `role="alert"`. Un error deshabilita "Continuar" y el botón dice por qué.
- **Campos:** altura 44px, borde `text-muted`; `inferred` con borde ámbar de 2px y chip "Sugerido, revisar" + botón "Confirmar".
- **Mapa:** interruptor "Por tratamiento | Por rinde" arriba a la izquierda, leyenda arriba a la derecha, norte abajo a la izquierda, escala abajo a la derecha. Franjas con problema: borde ámbar de 3px.
- **Estados de todas las pantallas:** cargando = esqueleto en `ground` + "Calculando…"; error = aviso + "Reintentar" sin perder lo cargado; vacío = "Dibujá el lote o subí un GeoJSON" + "Cargar ejemplo (lote demo)".
- **Foco:** contorno de 3px en `focus` con separación de 2px, en todo elemento interactivo.

## Do's and Don'ts

- Do: mostrar siempre el IC junto al número, en palabras y dibujado.
- Do: poner la palabra del veredicto en todo lugar donde aparezca su color.
- Do: usar números tabulares en toda cifra que se compare.
- Do: sacar todo número de la pantalla del JSON del motor; nada escrito a mano.
- Do: dibujar los bloques como grupos de franjas vecinas con línea gruesa entre bloques.
- Don't: tarjetas con sombra para cada dato, ni tarjetas anidadas.
- Don't: mostrar los tratamientos agrupados en columnas contiguas (el error que el producto denuncia).
- Don't: usar el verde del veredicto como fondo de área, ni rojo/verde como única señal.
- Don't: depender de la imagen satelital: todo tiene que leerse igual en el plano, que es el respaldo sin internet.
- Don't: degradés, íconos en círculos de color, kicker sobre los títulos.

## Motion

- **Approach:** minimal-functional.
- **Easing:** enter(ease-out) exit(ease-out) move(ease-in-out)
- **Duration:** micro(80ms) short(200ms) medium(300ms) long(500ms)
- **The one authored moment:** al abrir el Informe, la barra del IC se dibuja desde el estimado (500ms) y después cae el sello (250ms). Al cambiar el modo de semáforo: "Recalculando…" y los valores que cambiaron se resaltan con fondo ámbar tenue que se apaga en 1,5s.
- Todo respeta `prefers-reduced-motion`.

## Decisions Log

| Date | Decision | Rationale |
|------|----------|-----------|
| 2026-11-28 | Sistema inicial "Ticket de balanza + plano de mensura" | /design-consultation; memorable: "acá el número es de verdad". Subagente independiente coincidió en Archivo; de él salen el ticket, el plano y el sello. |
| 2026-11-28 | Franjas en verde con testigo rayado suave | Elegido por el equipo sobre 3 alternativas (tierra, azul suave, contraste). El verde del veredicto queda acotado al sello, el titular y la barra del IC. |
| 2026-11-28 | Cabeceras en cuadriculado gris | Para no confundirlas con el rayado del testigo. |
| 2026-11-28 | Productos sin orden con paleta categórica | Default del agente: una escala verde sugiere un orden que entre híbridos o fungicidas no existe. Revisar si el equipo prefiere verdes también acá. |
| 2026-11-28 | Fuentes alojadas en vendor/ | El SPEC pide que la demo no dependa de CDN. |
| 2026-11-28 | Productos: `#1F7373` y `#9A6416` en lugar de `#2A8C8C` y `#B7791F` | Con etiqueta blanca, los originales no llegaban a contraste 4,5:1. |
| 2026-11-28 | Imagen satelital por defecto en el mapa, plano como respaldo | Pedido del equipo: el productor reconoce su lote en la foto. Sobre satélite, perímetro y contorno de bloques en blanco; norte, escala y atribución con fondo blanco. Las imágenes se piden a Esri con las coordenadas del lote. |
