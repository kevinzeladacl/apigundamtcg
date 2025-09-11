from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import pandas as pd
import os
import sys
from datetime import datetime, date
from typing import List, Dict, Any, Optional
import asyncio
import uvicorn
import concurrent.futures
import threading
import time

# Importar funciones del scraper
from get_pricing import scrape_with_requests, scrape_with_selenium

app = FastAPI(
    title="Gundam Card Prices API",
    description="API para obtener precios de cartas de Gundam Card Game",
    version="1.0.0"
)

# Configurar CORS
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^https?://(localhost:4200|localhost:3000|.*\.tcgapp\.dev|tcgapp\.dev)$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global state for background operations
background_status = {
    "is_running": False,
    "start_time": None,
    "status": "idle",
    "progress": 0,
    "error": None,
    "last_update": None
}

# Configuration
SCRAPING_TIMEOUT = 300  # 5 minutes max for scraping
MAX_RETRIES = 2

# Thread lock for background operations
background_lock = threading.Lock()

# URLs de los starter decks
URLS = [
    'https://www.tcgplayer.com/categories/trading-and-collectible-card-games/gundam-card-game/price-guides/starter-deck-01-heroic-beginnings',
    'https://www.tcgplayer.com/categories/trading-and-collectible-card-games/gundam-card-game/price-guides/starter-deck-02-wings-of-advance',
    'https://www.tcgplayer.com/categories/trading-and-collectible-card-games/gundam-card-game/price-guides/starter-deck-03-zeons-rush',
    'https://www.tcgplayer.com/categories/trading-and-collectible-card-games/gundam-card-game/price-guides/starter-deck-04-seed-strike',
    'https://www.tcgplayer.com/categories/trading-and-collectible-card-games/gundam-card-game/price-guides/newtype-rising'
]

def get_today_filename() -> str:
    """Genera el nombre del archivo con la fecha actual"""
    today = date.today().strftime("%Y-%m-%d")
    return f"cards_price_{today}.csv"

def find_latest_price_file() -> tuple[bool, str, bool]:
    """
    Busca el archivo de precios más reciente disponible
    Returns: (found, filename, is_current_day)
    """
    today_filename = get_today_filename()
    
    # Verificar si existe el archivo de hoy
    if os.path.exists(today_filename):
        return True, today_filename, True
    
    # Buscar archivos de días anteriores (máximo 7 días hacia atrás)
    import datetime as dt
    
    available_files = []
    for days_back in range(1, 8):  # Buscar hasta 7 días atrás
        date_back = dt.date.today() - dt.timedelta(days=days_back)
        filename_back = f"cards_price_{date_back.strftime('%Y-%m-%d')}.csv"
        
        if os.path.exists(filename_back):
            # Obtener fecha de modificación del archivo
            mod_time = os.path.getmtime(filename_back)
            available_files.append((filename_back, mod_time, days_back))
    
    if available_files:
        # Ordenar por el más reciente (menor días hacia atrás)
        available_files.sort(key=lambda x: x[2])  # Ordenar por days_back
        latest_file = available_files[0][0]
        print(f"Using fallback file: {latest_file} ({available_files[0][2]} days old)")
        return True, latest_file, False
    
    return False, today_filename, False

def check_file_exists_and_current() -> tuple[bool, str]:
    """
    Verifica si existe un archivo de precios actual (compatibilidad)
    Returns: (exists_and_current, filename)
    """
    found, filename, is_current = find_latest_price_file()
    return is_current, filename

def cleanup_old_files(keep_days: int = 7):
    """
    Limpia archivos antiguos, manteniendo los últimos N días
    """
    import datetime as dt
    
    cutoff_date = dt.date.today() - dt.timedelta(days=keep_days)
    
    for file in os.listdir('.'):
        if file.startswith('cards_price_') and file.endswith('.csv'):
            try:
                # Extraer fecha del nombre del archivo
                date_str = file.replace('cards_price_', '').replace('.csv', '')
                file_date = dt.datetime.strptime(date_str, '%Y-%m-%d').date()
                
                if file_date < cutoff_date:
                    os.remove(file)
                    print(f"Archivo antiguo eliminado: {file}")
            except:
                pass

def update_background_status(status: str, progress: int = 0, error: str = None):
    """Update the global background status"""
    global background_status
    background_status.update({
        "status": status,
        "progress": progress,
        "error": error,
        "last_update": datetime.now().isoformat()
    })

async def run_scraping_with_timeout():
    """
    Run scraping with timeout in a separate thread
    """
    def scrape_worker():
        try:
            update_background_status("Starting scraping...", 10)
            
            # Intentar primero con requests
            update_background_status("Trying with requests...", 25)
            data = scrape_with_requests(URLS)
            
            # Si falla, intentar con Selenium
            if data is None or len(data) == 0:
                update_background_status("Fallback to Selenium...", 50)
                data = scrape_with_selenium(URLS)
            
            if data is None or len(data) == 0:
                raise Exception("No se pudieron obtener datos de precios")
            
            # Guardar datos
            update_background_status("Saving data...", 75)
            filename = get_today_filename()
            df = pd.DataFrame(data)
            df.to_csv(filename, index=False, encoding='utf-8')
            
            update_background_status("Completed", 100)
            return filename, len(data)
            
        except Exception as e:
            update_background_status("Error", 0, str(e))
            raise e
    
    # Run in thread pool with timeout
    with concurrent.futures.ThreadPoolExecutor() as executor:
        try:
            future = executor.submit(scrape_worker)
            result = future.result(timeout=SCRAPING_TIMEOUT)
            return result
        except concurrent.futures.TimeoutError:
            update_background_status("Timeout", 0, f"Scraping timed out after {SCRAPING_TIMEOUT} seconds")
            raise HTTPException(status_code=504, detail="Scraping operation timed out")
        except Exception as e:
            update_background_status("Error", 0, str(e))
            raise e

async def generate_price_data_background_silent():
    """
    Start background data generation silently (no return, just runs)
    """
    global background_status
    
    with background_lock:
        if background_status["is_running"]:
            return
        
        background_status["is_running"] = True
        background_status["start_time"] = datetime.now().isoformat()
        update_background_status("Starting", 0)
    
    try:
        filename, count = await run_scraping_with_timeout()
        
        with background_lock:
            background_status["is_running"] = False
            
        print(f"Background generation completed: {filename} with {count} cards")
        
        # Limpiar archivos antiguos después de generar exitosamente
        cleanup_old_files(7)
        
    except Exception as e:
        with background_lock:
            background_status["is_running"] = False
        print(f"Background generation failed: {e}")

async def generate_price_data_background(background_tasks: BackgroundTasks):
    """
    Start background data generation if not already running
    """
    global background_status
    
    with background_lock:
        if background_status["is_running"]:
            return False, "Background operation already in progress"
        
        background_status["is_running"] = True
        background_status["start_time"] = datetime.now().isoformat()
        update_background_status("Starting", 0)
    
    try:
        filename, count = await run_scraping_with_timeout()
        
        with background_lock:
            background_status["is_running"] = False
            
        # Limpiar archivos antiguos después de generar exitosamente
        cleanup_old_files(7)
            
        return True, f"Data generated successfully: {filename} with {count} cards"
        
    except Exception as e:
        with background_lock:
            background_status["is_running"] = False
            
        raise e

async def generate_price_data() -> str:
    """
    Genera los datos de precios - versión simplificada para compatibilidad
    """
    try:
        filename, count = await run_scraping_with_timeout()
        print(f"Datos guardados en: {filename}")
        print(f"Total de cartas: {count}")
        return filename
    except Exception as e:
        print(f"Error generando datos: {e}")
        raise e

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
    limit: Optional[int] = None,
    force_refresh: bool = False
):
    """
    Obtiene todas las cartas con filtros opcionales
    Siempre devuelve datos, aunque sean del día anterior
    """
    # Buscar archivo más reciente disponible
    found, filename, is_current_day = find_latest_price_file()
    
    # Si no hay archivo del día actual y no está corriendo generación, iniciar una
    if not is_current_day and not background_status["is_running"]:
        print("Starting background generation for today's data...")
        # Iniciar generación en background pero no esperar
        try:
            asyncio.create_task(generate_price_data_background_silent())
        except:
            pass  # Si falla, continuar con datos existentes
    
    # Si no hay datos en absoluto
    if not found:
        raise HTTPException(
            status_code=404,
            detail="No price data available. Use POST /generate to start data generation, then check /status for progress."
        )
    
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
    
    # Extraer fecha del archivo para informar al usuario
    import re
    date_match = re.search(r'cards_price_(\d{4}-\d{2}-\d{2})\.csv', filename)
    file_date = date_match.group(1) if date_match else "unknown"
    
    return {
        "data": cards,
        "count": len(cards),
        "data_date": file_date,
        "is_current_day": is_current_day,
        "current_date": date.today().isoformat(),
        "data_age_days": 0 if is_current_day else (date.today() - date.fromisoformat(file_date)).days,
        "background_generation_running": background_status["is_running"],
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
    # Buscar archivo más reciente disponible
    found, filename, is_current_day = find_latest_price_file()
    
    # Si no hay archivo del día actual y no está corriendo generación, iniciar una
    if not is_current_day and not background_status["is_running"]:
        try:
            asyncio.create_task(generate_price_data_background_silent())
        except:
            pass
    
    if not found:
        raise HTTPException(
            status_code=404,
            detail="No price data available. Use POST /generate to start data generation."
        )
    
    # Cargar datos
    df = load_price_data(filename)
    
    # Buscar en nombre del producto
    results = df[df['product_name'].str.contains(query, case=False, na=False)]
    
    cards = results.to_dict('records')
    
    # Extraer fecha del archivo
    import re
    date_match = re.search(r'cards_price_(\d{4}-\d{2}-\d{2})\.csv', filename)
    file_date = date_match.group(1) if date_match else "unknown"
    
    return {
        "query": query,
        "data": cards,
        "count": len(cards),
        "data_date": file_date,
        "is_current_day": is_current_day,
        "data_age_days": 0 if is_current_day else (date.today() - date.fromisoformat(file_date)).days,
        "background_generation_running": background_status["is_running"]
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
async def refresh_data(background_tasks: BackgroundTasks, force_sync: bool = False):
    """
    Fuerza la regeneración de datos de precios
    
    - force_sync=True: Ejecuta síncronamente (puede causar timeout)
    - force_sync=False: Ejecuta en background (recomendado)
    """
    if force_sync:
        # Synchronous execution (may timeout)
        try:
            filename = await generate_price_data()
            df = load_price_data(filename)
            
            return {
                "message": "Datos actualizados correctamente",
                "filename": filename,
                "total_cards": len(df),
                "generated_date": date.today().isoformat(),
                "execution": "synchronous"
            }
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"Error al actualizar datos: {str(e)}"
            )
    else:
        # Background execution (recommended)
        try:
            success, message = await generate_price_data_background(background_tasks)
            
            if success:
                return {
                    "message": "Background refresh started",
                    "status": "started",
                    "check_status_at": "/status",
                    "execution": "background"
                }
            else:
                return {
                    "message": message,
                    "status": "already_running",
                    "check_status_at": "/status",
                    "execution": "background"
                }
                
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"Error starting background refresh: {str(e)}"
            )

@app.get("/status")
async def get_background_status():
    """
    Get the status of background operations and available files
    """
    global background_status
    found, filename, is_current_day = find_latest_price_file()
    
    # Buscar todos los archivos disponibles
    import datetime as dt
    available_files = []
    for days_back in range(0, 8):
        date_back = dt.date.today() - dt.timedelta(days=days_back)
        filename_check = f"cards_price_{date_back.strftime('%Y-%m-%d')}.csv"
        if os.path.exists(filename_check):
            file_size = os.path.getsize(filename_check)
            mod_time = os.path.getmtime(filename_check)
            available_files.append({
                "filename": filename_check,
                "date": date_back.strftime('%Y-%m-%d'),
                "days_old": days_back,
                "size_bytes": file_size,
                "last_modified": dt.datetime.fromtimestamp(mod_time).isoformat(),
                "is_current": days_back == 0
            })
    
    return {
        "background_operation": background_status,
        "current_data_file": {
            "found": found,
            "filename": filename if found else None,
            "is_current_day": is_current_day,
            "last_modified": os.path.getmtime(filename) if found else None
        },
        "available_files": available_files,
        "server_time": datetime.now().isoformat()
    }

@app.post("/generate")
async def start_background_generation(background_tasks: BackgroundTasks):
    """
    Start background data generation (non-blocking)
    """
    try:
        success, message = await generate_price_data_background(background_tasks)
        
        if success:
            return {
                "message": "Background generation started",
                "status": "started",
                "check_status_at": "/status"
            }
        else:
            return {
                "message": message,
                "status": "already_running",
                "check_status_at": "/status"
            }
            
    except Exception as e:
        return {
            "message": f"Failed to start generation: {str(e)}",
            "status": "error"
        }

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "data_file_exists": check_file_exists_and_current()[0],
        "background_running": background_status["is_running"]
    }

if __name__ == "__main__":
    uvicorn.run(
        app, 
        host="0.0.0.0", 
        port=8000,
        timeout_keep_alive=30,
        timeout_graceful_shutdown=10,
        limit_max_requests=1000,
        limit_concurrency=100
    )