# Demeter (alephack)

Ensayos a campo con rigor estadístico para productores: diseña bloques y franjas con la maquinaria del productor, limpia el rinde y dice cuánto rindió más, cuánto ganó y qué tan seguro es. Hackathon Aleph.

## Cómo correrlo

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt   # Linux/Mac: .venv/bin/python
.venv/Scripts/python -m pytest backend/tests               # tests
.venv/Scripts/python -m backend.demo                       # el motor recupera el efecto real
```

Salida esperada de la demo (resumen):

```
N alto  +600  →  +607 (de +180 a +1.033)
Sin bloques, comparando una franja de N alto contra una de testigo: de 16 comparaciones
posibles, el resultado va de +205 a +1.183 kg/ha (real: +600).
```

## Documentación

- `docs/SPEC.md`: qué hay que construir (spec vigente).
- `docs/designs/informe-cosecha-hackaton.md`: por qué (design doc y revisiones).
