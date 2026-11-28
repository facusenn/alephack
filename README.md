# Demeter (alephack)

Ensayos a campo con rigor estadístico para productores: diseña bloques y franjas con la maquinaria del productor, limpia el rinde y dice cuánto rindió más, cuánto ganó y qué tan seguro es. Hackathon Aleph.

## Cómo correrlo

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt   # Linux/Mac: .venv/bin/python
.venv/Scripts/python -m pytest backend/tests               # tests
.venv/Scripts/python -m backend.demo                       # el motor recupera el efecto real
.venv/Scripts/python -m backend.demo soja_fungicida        # otro de los 5 ensayos de ejemplo
.venv/Scripts/python -m uvicorn backend.app:app --reload  # API en http://localhost:8000 (docs en /docs)
```

La demo toma un ensayo diseñado sobre el lote demo (`data/sample/ensayos_ejemplo/`), le simula la cosecha con efectos conocidos y muestra que el análisis los encuentra. Salida esperada (resumen):

```
Híbridos de maíz en el lote demo: 12 franjas de 8.4 m en 4 bloques.
Híbrido B   +600   +650 (de +145 a +1.155)
Sin bloques, comparando una franja de Híbrido B contra una de Híbrido habitual: de 16
comparaciones posibles, el resultado va de -35 a +1.063 kg/ha (real: +600).
```

El diseño, la ambientación y los datos satelitales están en `backend/engine/` (ver `backend/README.md`).

## Documentación

- `docs/SPEC.md`: qué hay que construir (spec vigente).
- `docs/designs/informe-cosecha-hackaton.md`: por qué (design doc y revisiones).
