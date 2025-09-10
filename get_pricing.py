import requests
from bs4 import BeautifulSoup
import pandas as pd
import sys
import re
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
import time

def scrape_with_requests(urls):
    """Intenta scraping con requests/BeautifulSoup para múltiples URLs"""
    print("Intentando scraping con requests...")
    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'}
    
    all_data = []
    for i, url in enumerate(urls, 1):
        print(f"Procesando URL {i}/{len(urls)}: {url.split('/')[-1]}")
        try:
            response = requests.get(url, headers=headers, timeout=10)
            response.raise_for_status()
            soup = BeautifulSoup(response.content, 'html.parser')
            
            table = soup.find('table')
            if table:
                data = extract_data_from_table(table)
                if data:
                    # Agregar información del deck
                    deck_name = url.split('/')[-1].replace('-', ' ').title()
                    for card in data:
                        card['deck'] = deck_name
                    all_data.extend(data)
            else:
                print(f"No se encontró tabla con requests para {url.split('/')[-1]}. La página requiere JavaScript.")
        except requests.RequestException as e:
            print(f"Error con requests para {url.split('/')[-1]}: {e}")
    
    return all_data if all_data else None

def scrape_with_selenium(urls):
    """Scraping con Selenium para páginas que requieren JavaScript"""
    print("Intentando scraping con Selenium...")
    
    chrome_options = Options()
    chrome_options.add_argument('--headless')  # Ejecutar sin ventana
    chrome_options.add_argument('--no-sandbox')
    chrome_options.add_argument('--disable-dev-shm-usage')
    chrome_options.add_argument('--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36')
    
    all_data = []
    
    try:
        driver = webdriver.Chrome(options=chrome_options)
        
        for i, url in enumerate(urls, 1):
            print(f"\n=== Procesando URL {i}/{len(urls)}: {url.split('/')[-1]} ===")
            driver.get(url)
            
            # Esperar a que la página cargue
            print("Esperando que la página cargue...")
            time.sleep(5)
            
            # Realizar scroll y load more para esta URL
            data_for_url = process_single_url_with_selenium(driver, url)
            
            if data_for_url:
                # Agregar información del deck
                deck_name = url.split('/')[-1].replace('-', ' ').title()
                for card in data_for_url:
                    card['deck'] = deck_name
                all_data.extend(data_for_url)
                print(f"Extraídas {len(data_for_url)} cartas de {deck_name}")
            else:
                print(f"No se pudieron extraer datos de {url.split('/')[-1]}")
        
        driver.quit()
        return all_data if all_data else None
            
    except Exception as e:
        print(f"Error configurando Selenium: {e}")
        print("Asegúrate de tener ChromeDriver instalado")
        return None

def process_single_url_with_selenium(driver, url):
    """Procesa una URL individual con Selenium"""
    # Scroll para cargar todas las cartas con múltiples intentos
    print("Realizando scroll para cargar todas las cartas...")
    
    # Contar cartas iniciales
    initial_rows = len(driver.find_elements(By.CSS_SELECTOR, 'table tr'))
    print(f"Cartas iniciales detectadas: {initial_rows}")
    
    scroll_attempts = 0
    max_attempts = 10
    no_change_count = 0
    
    while scroll_attempts < max_attempts and no_change_count < 3:
        last_height = driver.execute_script("return document.body.scrollHeight")
        last_rows = len(driver.find_elements(By.CSS_SELECTOR, 'table tr'))
        
        # Scroll más agresivo
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        time.sleep(3)  # Esperar más tiempo
        
        # Scroll adicional por si acaso
        driver.execute_script("window.scrollBy(0, 1000);")
        time.sleep(2)
        
        # Verificar cambios
        new_height = driver.execute_script("return document.body.scrollHeight")
        new_rows = len(driver.find_elements(By.CSS_SELECTOR, 'table tr'))
        
        print(f"Intento {scroll_attempts + 1}: {new_rows} filas detectadas")
        
        if new_height == last_height and new_rows == last_rows:
            no_change_count += 1
        else:
            no_change_count = 0
            
        scroll_attempts += 1
    
    final_rows = len(driver.find_elements(By.CSS_SELECTOR, 'table tr'))
    print(f"Scroll completado. Total de filas detectadas: {final_rows}")
    
    # Si aún no tenemos todas las cartas, intentar cargar más contenido
    if final_rows < 33:  # 32 cartas + 1 header
        print("Intentando cargar más contenido...")
        
        # Buscar y clickear botones "Load More" múltiples veces
        load_attempts = 0
        while load_attempts < 5:
            load_more_buttons = driver.find_elements(By.XPATH, "//*[contains(text(), 'Load') or contains(text(), 'More') or contains(text(), 'Show') or contains(@class, 'load') or contains(@class, 'more')]")
            
            if not load_more_buttons:
                # Buscar también por otros selectores comunes
                load_more_buttons = driver.find_elements(By.CSS_SELECTOR, "button[class*='load'], button[class*='more'], .load-more, .show-more")
            
            if load_more_buttons:
                for button in load_more_buttons:
                    try:
                        if button.is_displayed() and button.is_enabled():
                            driver.execute_script("arguments[0].click();", button)
                            time.sleep(4)  # Esperar más tiempo
                            print(f"Botón clickeado en intento {load_attempts + 1}")
                            
                            # Verificar si se cargaron más filas
                            new_total_rows = len(driver.find_elements(By.CSS_SELECTOR, 'table tr'))
                            print(f"Filas después del click: {new_total_rows}")
                            
                            if new_total_rows > final_rows:
                                final_rows = new_total_rows
                                print(f"¡Más contenido cargado! Total ahora: {final_rows}")
                            break
                    except Exception as e:
                        print(f"Error clickeando botón: {e}")
                        continue
            else:
                print("No se encontraron más botones de carga")
                break
            
            load_attempts += 1
            
            # Si ya tenemos 32+ cartas, salir
            if final_rows >= 33:
                break
    
    print("Scroll completado. Buscando tabla...")
    
    # Buscar tabla con los headers específicos
    try:
        # Buscar tabla que contenga los headers esperados
        tables = driver.find_elements(By.TAG_NAME, 'table')
        
        for table in tables:
            soup_table = BeautifulSoup(table.get_attribute('outerHTML'), 'html.parser')
            headers = soup_table.find_all('th')
            header_text = [th.get_text(strip=True).lower() for th in headers]
            
            # Verificar si contiene los headers esperados
            expected_headers = ['product name', 'printing', 'condition', 'rarity', 'number', 'market price']
            if any(header in ' '.join(header_text) for header in expected_headers):
                print("Tabla encontrada con headers correctos")
                return extract_data_from_table_with_headers(soup_table)
        
        # Si no se encuentra tabla con headers, buscar por contenido general
        soup = BeautifulSoup(driver.page_source, 'html.parser')
        table = soup.find('table')
        
        if table:
            return extract_data_from_table_with_headers(table)
        else:
            print("No se encontró ninguna tabla")
            return None
        
    except Exception as e:
        print(f"Error buscando tabla: {e}")
        return None

def extract_data_from_table_with_headers(table):
    """Extrae datos de una tabla HTML usando los headers para identificar columnas"""
    rows = table.find_all('tr')
    if not rows:
        return []
    
    # Encontrar headers
    header_row = rows[0]
    headers = header_row.find_all(['th', 'td'])
    header_mapping = {}
    
    for i, header in enumerate(headers):
        header_text = header.get_text(strip=True).lower()
        if 'product name' in header_text or 'name' in header_text:
            header_mapping['product_name'] = i
        elif 'printing' in header_text:
            header_mapping['printing'] = i
        elif 'condition' in header_text:
            header_mapping['condition'] = i
        elif 'rarity' in header_text:
            header_mapping['rarity'] = i
        elif 'number' in header_text:
            header_mapping['number'] = i
        elif 'market price' in header_text or (header_text == 'market price'):
            header_mapping['market_price'] = i
    
    print(f"Headers encontrados: {header_mapping}")
    
    data = []
    for row in rows[1:]:  # Saltar header row
        cols = row.find_all('td')
        if len(cols) > 0:
            try:
                card_data = {}
                
                # Extraer datos según mapping de headers
                if 'product_name' in header_mapping and len(cols) > header_mapping['product_name']:
                    card_data['product_name'] = cols[header_mapping['product_name']].get_text(strip=True)
                else:
                    card_data['product_name'] = 'N/A'
                
                if 'printing' in header_mapping and len(cols) > header_mapping['printing']:
                    card_data['printing'] = cols[header_mapping['printing']].get_text(strip=True)
                else:
                    card_data['printing'] = 'N/A'
                
                if 'condition' in header_mapping and len(cols) > header_mapping['condition']:
                    condition_text = cols[header_mapping['condition']].get_text(strip=True)
                    # Extraer solo la primera condición válida
                    conditions = ['Near Mint', 'Lightly Played', 'Moderately Played', 'Heavily Played', 'Damaged']
                    found_condition = 'N/A'
                    for condition in conditions:
                        if condition in condition_text:
                            found_condition = condition
                            break
                    card_data['condition'] = found_condition
                else:
                    card_data['condition'] = 'N/A'
                
                if 'rarity' in header_mapping and len(cols) > header_mapping['rarity']:
                    card_data['rarity'] = cols[header_mapping['rarity']].get_text(strip=True)
                else:
                    card_data['rarity'] = 'N/A'
                
                if 'number' in header_mapping and len(cols) > header_mapping['number']:
                    card_data['number'] = cols[header_mapping['number']].get_text(strip=True)
                else:
                    card_data['number'] = 'N/A'
                
                if 'market_price' in header_mapping and len(cols) > header_mapping['market_price']:
                    price_text = cols[header_mapping['market_price']].get_text(strip=True)
                    # Limpiar el precio - buscar pattern $X.XX
                    price_match = re.search(r'\$\d+\.\d+', price_text)
                    card_data['market_price'] = price_match.group() if price_match else price_text
                else:
                    card_data['market_price'] = 'N/A'
                
                # Solo agregar si tiene datos útiles
                if any(value != 'N/A' for value in card_data.values()):
                    data.append(card_data)
                    
            except Exception as e:
                print(f"Error procesando fila: {e}")
                continue
    
    return data

def extract_data_from_table(table):
    """Función de fallback para extraer datos sin headers específicos"""
    return extract_data_from_table_with_headers(table)

def main():
    # URLs de los 4 starter decks
    urls = [
        'https://www.tcgplayer.com/categories/trading-and-collectible-card-games/gundam-card-game/price-guides/starter-deck-01-heroic-beginnings',
        'https://www.tcgplayer.com/categories/trading-and-collectible-card-games/gundam-card-game/price-guides/starter-deck-02-wings-of-advance',
        'https://www.tcgplayer.com/categories/trading-and-collectible-card-games/gundam-card-game/price-guides/starter-deck-03-zeons-rush',
        'https://www.tcgplayer.com/categories/trading-and-collectible-card-games/gundam-card-game/price-guides/starter-deck-04-seed-strike'
    ]
    
    print(f"Iniciando extracción de datos de {len(urls)} starter decks...")
    
    # Intentar primero con requests
    data = scrape_with_requests(urls)
    
    # Si falla, intentar con Selenium
    if data is None or len(data) == 0:
        print("Fallback a Selenium debido a contenido JavaScript...")
        data = scrape_with_selenium(urls)
    
    if data is None or len(data) == 0:
        print("No se pudieron obtener datos. Posibles causas:")
        print("1. La página requiere JavaScript (instala selenium y chromedriver)")
        print("2. La estructura de la página ha cambiado")
        print("3. El sitio bloquea bots")
        sys.exit(1)
    
    # Guardar datos
    df = pd.DataFrame(data)
    df.to_csv('cards_price.csv', index=False, encoding='utf-8')
    print(f"\n=== RESUMEN FINAL ===")
    print(f"Total de cartas extraídas: {len(data)}")
    
    # Mostrar resumen por deck
    deck_counts = df['deck'].value_counts() if 'deck' in df.columns else {}
    for deck, count in deck_counts.items():
        print(f"- {deck}: {count} cartas")
    
    print(f"Archivo guardado: cards_price.csv")

if __name__ == "__main__":
    main()

