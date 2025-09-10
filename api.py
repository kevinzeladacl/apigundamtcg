from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
import pandas as pd
import os
import sys
from datetime import datetime, date
from typing import List, Dict, Any, Optional
import asyncio
import uvicorn

# Importar funciones del scraper
from get_pricing import scrape_with_requests, scrape_with_selenium

app = FastAPI(
    title="Gundam Card Prices API",
    description="API para obtener precios de cartas de Gundam Card Game",
    version="1.0.0"
)

# URLs de los starter decks
URLS = [
    'https://www.tcgplayer.com/categories/trading-and-collectible-card-games/gundam-card-game/price-guides/starter-deck-01-heroic-beginnings',
    'https://www.tcgplayer.com/categories/trading-and-collectible-card-games/gundam-card-game/price-guides/starter-deck-02-wings-of-advance',
    'https://www.tcgplayer.com/categories/trading-and-collectible-card-games/gundam-card-game/price-guides/starter-deck-03-zeons-rush',
    'https://www.tcgplayer.com/categories/trading-and-collectible-card-games/gundam-card-game/price-guides/starter-deck-04-seed-strike'
]

def get_today_filename() -> str:
    """Genera el nombre del archivo con la fecha actual"""
    today = date.today().strftime("%Y-%m-%d")
    return f"cards_price_{today}.csv"

def check_file_exists_and_current() -> tuple[bool, str]:
    """
    Verifica si existe un archivo de precios actual
    Returns: (exists_and_current, filename)
    """
    today_filename = get_today_filename()
    
    # Verificar si existe el archivo de hoy
    if os.path.exists(today_filename):
        return True, today_filename
    
    # Buscar archivos de días anteriores para limpiar
    for file in os.listdir('.'):
        if file.startswith('cards_price_') and file.endswith('.csv'):
            # Si encontramos archivos antiguos, los eliminamos
            if file != today_filename:
                try:
                    os.remove(file)
                    print(f"Archivo antiguo eliminado: {file}")
                except:
                    pass
    
    return False, today_filename

async def generate_price_data() -> str:
    """
    Genera los datos de precios y guarda en archivo con fecha
    Returns: nombre del archivo generado
    """
    print("Iniciando generación de datos de precios...")
    
    # Intentar primero con requests
    data = scrape_with_requests(URLS)
    
    # Si falla, intentar con Selenium
    if data is None or len(data) == 0:
        print("Fallback a Selenium debido a contenido JavaScript...")
        data = scrape_with_selenium(URLS)
    
    if data is None or len(data) == 0:
        raise HTTPException(
            status_code=500,
            detail="No se pudieron obtener datos de precios"
        )
    
    # Guardar datos con fecha en el nombre
    filename = get_today_filename()
    df = pd.DataFrame(data)
    df.to_csv(filename, index=False, encoding='utf-8')
    
    print(f"Datos guardados en: {filename}")
    print(f"Total de cartas: {len(data)}")
    
    return filename

def load_price_data(filename: str) -> pd.DataFrame:
    """Carga los datos de precios desde archivo CSV"""
    try:
        return pd.read_csv(filename)
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error al cargar datos: {str(e)}"
        )

@app.get("/")
async def root():
    """Endpoint raíz con información de la API"""
    return {
        "message": "Gundam Card Prices API",
        "version": "1.0.0",
        "endpoints": [
            "/cards - Obtener todas las cartas",
            "/cards/{deck_name} - Filtrar por deck",
            "/cards/search/{query} - Buscar cartas",
            "/stats - Estadísticas de precios",
            "/refresh - Forzar actualización de datos"
        ]
    }

@app.get("/cards")
async def get_all_cards(
    deck: Optional[str] = None,
    rarity: Optional[str] = None,
    limit: Optional[int] = None
):
    """
    Obtiene todas las cartas con filtros opcionales
    """
    # Verificar si necesitamos generar datos
    exists_current, filename = check_file_exists_and_current()
    
    if not exists_current:
        print("Generando datos frescos...")
        filename = await generate_price_data()
    
    # Cargar datos
    df = load_price_data(filename)
    
    # Aplicar filtros
    if deck:
        df = df[df['deck'].str.contains(deck, case=False, na=False)]
    
    if rarity:
        df = df[df['rarity'].str.upper() == rarity.upper()]
    
    if limit:
        df = df.head(limit)
    
    # Convertir a formato JSON
    cards = df.to_dict('records')
    
    return {
        "data": cards,
        "count": len(cards),
        "generated_date": date.today().isoformat(),
        "filters": {
            "deck": deck,
            "rarity": rarity,
            "limit": limit
        }
    }

@app.get("/cards/search/{query}")
async def search_cards(query: str):
    """
    Busca cartas por nombre
    """
    # Verificar si necesitamos generar datos
    exists_current, filename = check_file_exists_and_current()
    
    if not exists_current:
        filename = await generate_price_data()
    
    # Cargar datos
    df = load_price_data(filename)
    
    # Buscar en nombre del producto
    results = df[df['product_name'].str.contains(query, case=False, na=False)]
    
    cards = results.to_dict('records')
    
    return {
        "query": query,
        "data": cards,
        "count": len(cards),
        "generated_date": date.today().isoformat()
    }

@app.get("/decks")
async def get_decks():
    """
    Obtiene la lista de decks disponibles
    """
    # Verificar si necesitamos generar datos
    exists_current, filename = check_file_exists_and_current()
    
    if not exists_current:
        filename = await generate_price_data()
    
    # Cargar datos
    df = load_price_data(filename)
    
    deck_stats = df['deck'].value_counts().to_dict()
    
    return {
        "decks": deck_stats,
        "total_decks": len(deck_stats),
        "generated_date": date.today().isoformat()
    }

@app.get("/stats")
async def get_price_stats():
    """
    Obtiene estadísticas de precios
    """
    # Verificar si necesitamos generar datos
    exists_current, filename = check_file_exists_and_current()
    
    if not exists_current:
        filename = await generate_price_data()
    
    # Cargar datos
    df = load_price_data(filename)
    
    # Convertir precios a numérico
    df['price_numeric'] = df['market_price'].str.replace('$', '').astype(float)
    
    stats = {
        "total_cards": len(df),
        "price_stats": {
            "min": df['price_numeric'].min(),
            "max": df['price_numeric'].max(),
            "mean": round(df['price_numeric'].mean(), 2),
            "median": round(df['price_numeric'].median(), 2)
        },
        "rarity_distribution": df['rarity'].value_counts().to_dict(),
        "printing_distribution": df['printing'].value_counts().to_dict(),
        "deck_distribution": df['deck'].value_counts().to_dict(),
        "generated_date": date.today().isoformat()
    }
    
    return stats

@app.post("/refresh")
async def refresh_data():
    """
    Fuerza la regeneración de datos de precios
    """
    try:
        filename = await generate_price_data()
        df = load_price_data(filename)
        
        return {
            "message": "Datos actualizados correctamente",
            "filename": filename,
            "total_cards": len(df),
            "generated_date": date.today().isoformat()
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error al actualizar datos: {str(e)}"
        )

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "data_file_exists": check_file_exists_and_current()[0]
    }

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)