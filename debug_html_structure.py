"""Debug script to see actual HTML structure"""
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from bs4 import BeautifulSoup
import time
import re

try:
    from webdriver_manager.chrome import ChromeDriverManager
    service = Service(ChromeDriverManager().install())
except:
    service = None

chrome_options = Options()
chrome_options.add_argument('--headless')
chrome_options.add_argument('--no-sandbox')
chrome_options.add_argument('--disable-dev-shm-usage')

if service:
    driver = webdriver.Chrome(service=service, options=chrome_options)
else:
    driver = webdriver.Chrome(options=chrome_options)

driver.set_page_load_timeout(60)
driver.implicitly_wait(5)

url = "https://www.fragrantica.com/perfume/Lattafa-Perfumes/Khamrah-75805.html"
print(f"Loading {url}...")
driver.get(url)

WebDriverWait(driver, 30).until(
    lambda d: d.execute_script("return document.readyState") == "complete"
)
time.sleep(5)

html = driver.page_source
soup = BeautifulSoup(html, 'html.parser')

# Search for the actual vote numbers
print("\n=== SEARCHING FOR VOTE NUMBERS IN HTML ===")
target_numbers = ['149', '220', '2742', '10451', '3938']  # Longevity votes
for num in target_numbers:
    if num in html:
        idx = html.find(num)
        context = html[max(0, idx-200):idx+200]
        # Clean up
        context = re.sub(r'\s+', ' ', context)
        print(f"\n{num} found:")
        print(f"  Context: ...{context}...")

# Search for vote structure
print("\n=== SEARCHING FOR GRID-X DIVS ===")
all_grid_x = soup.find_all('div', class_='grid-x')
print(f"Found {len(all_grid_x)} grid-x divs")
for i, div in enumerate(all_grid_x[:20]):
    text = div.get_text(strip=True)
    if any(term in text.lower() for term in ['very weak', 'weak', 'moderate', 'long lasting', 'eternal', 'intimate', 'strong', 'enormous']):
        print(f"\n{i+1}. Grid-x with vote terms:")
        print(f"   Text: {text[:200]}")
        # Get HTML structure
        html_snippet = str(div)[:500]
        print(f"   HTML: {html_snippet}...")

driver.quit()

