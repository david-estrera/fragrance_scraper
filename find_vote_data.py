"""Find where vote data is stored"""
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
import time
import re
import json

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
driver.get(url)

WebDriverWait(driver, 30).until(
    lambda d: d.execute_script("return document.readyState") == "complete"
)
time.sleep(5)

html = driver.page_source

# Search for JSON data in script tags
print("=== SEARCHING FOR JSON DATA ===")
json_matches = re.findall(r'\{[^{}]*"very weak"[^{}]*\}', html, re.I)
if json_matches:
    print(f"Found {len(json_matches)} JSON matches with 'very weak'")
    for match in json_matches[:3]:
        print(f"  {match[:200]}...")

# Search for the actual numbers
print("\n=== SEARCHING FOR VOTE NUMBERS ===")
numbers = ['149', '220', '2742', '10451', '3938', '431', '4524', '9861', '2147']
for num in numbers:
    count = html.count(num)
    if count > 0:
        print(f"{num}: found {count} times")
        # Find first occurrence with context
        idx = html.find(num)
        if idx > 0:
            context = html[max(0, idx-150):idx+150]
            context = re.sub(r'\s+', ' ', context)
            # Look for nearby text
            if any(term in context.lower() for term in ['weak', 'moderate', 'long', 'eternal', 'intimate', 'strong', 'enormous']):
                print(f"  Context: ...{context[:300]}...")

# Try to find elements with these numbers
print("\n=== TRYING TO FIND ELEMENTS WITH VOTE DATA ===")
# Look for elements containing vote numbers
for num in ['149', '220', '2742']:
    # Try XPath
    try:
        elements = driver.find_elements("xpath", f"//*[contains(text(), '{num}')]")
        if elements:
            print(f"\nFound {len(elements)} elements containing '{num}':")
            for elem in elements[:3]:
                tag = elem.tag_name
                text = elem.text[:100]
                parent_text = elem.find_element("xpath", "..").text[:100] if elem.find_elements("xpath", "..") else ""
                print(f"  Tag: {tag}, Text: {text}")
                if 'weak' in parent_text.lower() or 'longevity' in parent_text.lower():
                    print(f"  ^^^ LONGEVITY RELATED!")
    except:
        pass

driver.quit()

