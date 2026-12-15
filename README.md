# trends-vs-news-ar

Pipeline de datos que compara lo que se busca en Google en Argentina
con lo que publican sus medios digitales.

## Pregunta

¿Cuánto acompañan los diarios argentinos lo que la gente busca?

## Fuentes

- SerpApi (Google Trends, Trending Now): tendencias diarias.
- BigQuery: historial de Google Trends y noticias de GDELT.

## Cómo correrlo

Requiere [uv](https://docs.astral.sh/uv/), una clave de SerpApi y una cuenta de servicio
de Google Cloud con acceso a BigQuery.

1. Instalar las dependencias: `uv sync`
2. Copiar `.env.example` a `.env` y completar los tres valores.
3. Descargar los datos en `data/raw/`:

   ```bash
   # Tendencias de los últimos 7 días (usa 1 búsqueda de SerpApi). Correr a diario.
   uv run --env-file .env python -m trends_vs_news_ar.fetch_serpapi

   # Noticias (BigQuery), por día argentino. Correr después del mediodía:
   # por defecto baja hasta ayer.
   uv run --env-file .env python -m trends_vs_news_ar.fetch_news --start 2026-12-01

   # Historial de tendencias (BigQuery). Google publica con demora:
   # por defecto baja hasta 3 días atrás.
   uv run --env-file .env python -m trends_vs_news_ar.fetch_trends_bq --start 2026-12-01
   ```

4. Unir los archivos de cada fuente en `data/combined/`, sin duplicados:

   ```bash
   uv run python -m trends_vs_news_ar.initial_load
   ```

5. Limpiar los datos y guardarlos como Parquet en `data/staging/`:

   ```bash
   uv run python -m trends_vs_news_ar.transform
   ```

   Si una tabla no tiene las columnas y tipos de `schemas.py`, se corta con un error.

Para correr los tests y el linter, igual que en el CI:

```bash
uv run pytest
uv run ruff check .
```

Lo que ya está descargado no se vuelve a bajar. Las decisiones de diseño están en
[docs/decisions.md](docs/decisions.md).

## Estado

En desarrollo.
