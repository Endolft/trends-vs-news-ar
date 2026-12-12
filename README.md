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

   # Historial de noticias y tendencias (BigQuery)
   uv run --env-file .env python -m trends_vs_news_ar.fetch_news --start 2026-12-01 --end 2026-12-05
   uv run --env-file .env python -m trends_vs_news_ar.fetch_trends_bq --start 2026-12-01 --end 2026-12-05
   ```

4. Unir el historial en `data/combined/`:

   ```bash
   uv run python -m trends_vs_news_ar.initial_load
   ```

Lo que ya está descargado no se vuelve a bajar. Las decisiones de diseño están en
[docs/decisions.md](docs/decisions.md).

## Estado

En desarrollo.
