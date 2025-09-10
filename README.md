# Gundam Card Prices API

API REST para obtener precios de cartas del Gundam Card Game desde TCGPlayer.

## Características

- **Actualización automática**: Los datos se regeneran automáticamente si el archivo es de un día anterior
- **Cache diario**: Los datos se guardan con fecha en el nombre para evitar consultas innecesarias
- **128 cartas**: Extrae precios de los 4 starter decks completos
- **Endpoints múltiples**: Búsqueda, filtrado y estadísticas

## Instalación

```bash
# Crear entorno virtual
python3 -m venv venv
source venv/bin/activate  # Linux/Mac
# venv\Scripts\activate   # Windows

# Instalar dependencias
pip install -r requirements.txt

# Instalar ChromeDriver para scraping
brew install chromedriver  # Mac
# O descargar desde https://chromedriver.chromium.org/
```

## Uso

### Iniciar API

```bash
# Desarrollo
uvicorn api:app --reload --host 0.0.0.0 --port 8000

# Producción
uvicorn api:app --host 0.0.0.0 --port 8000
```

La API estará disponible en: http://localhost:8000

### Endpoints

#### `GET /`
Información de la API y endpoints disponibles

#### `GET /health`
Health check del servicio

#### `GET /cards`
Obtiene todas las cartas con filtros opcionales
- `?deck=heroic` - Filtrar por deck
- `?rarity=LR` - Filtrar por rareza
- `?limit=10` - Limitar resultados

#### `GET /cards/search/{query}`
Busca cartas por nombre
- Ejemplo: `/cards/search/gundam`

#### `GET /decks`
Lista los decks disponibles con conteo de cartas

#### `GET /stats`
Estadísticas de precios y distribución

#### `POST /refresh`
Fuerza la regeneración de datos

## Ejemplos de uso

```bash
# Obtener todas las cartas
curl "http://localhost:8000/cards"

# Filtrar por deck
curl "http://localhost:8000/cards?deck=heroic&limit=5"

# Buscar cartas
curl "http://localhost:8000/cards/search/gundam"

# Estadísticas
curl "http://localhost:8000/stats"

# Forzar actualización
curl -X POST "http://localhost:8000/refresh"
```

## Estructura de datos

```json
{
  "data": [
    {
      "product_name": "Gundam",
      "printing": "Holofoil",
      "condition": "Near Mint",
      "rarity": "LR",
      "number": "ST01-001",
      "market_price": "$15.81",
      "deck": "Starter Deck 01 Heroic Beginnings"
    }
  ],
  "count": 128,
  "generated_date": "2025-09-09"
}
```

## Funcionamiento interno

1. **Primera consulta**: Genera archivo `cards_price_YYYY-MM-DD.csv` con datos frescos
2. **Consultas del mismo día**: Usa el archivo existente (sin scraping)
3. **Día siguiente**: Detecta archivo obsoleto, genera nuevo archivo con fecha actual
4. **Limpieza automática**: Elimina archivos de días anteriores

## Archivos generados

- `cards_price_2025-09-09.csv` - Datos del día actual
- Archivos anteriores se eliminan automáticamente

## Logs

El servidor muestra el progreso del scraping:
- URLs procesadas (4 starter decks)
- Cartas extraídas por deck (32 cada uno)
- Tiempo de procesamiento
- Errores si ocurren

## Desarrollo

El proyecto usa:
- **FastAPI**: Framework web rápido
- **Selenium**: Scraping de páginas JavaScript
- **Pandas**: Procesamiento de datos
- **BeautifulSoup**: Parsing HTML