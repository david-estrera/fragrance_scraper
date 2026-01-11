import cloudscraper
from bs4 import BeautifulSoup
import re

scraper = cloudscraper.create_scraper()
resp = scraper.get('https://www.fragrantica.com/perfume/Lattafa-Perfumes/Khamrah-75805.html')
soup = BeautifulSoup(resp.content, 'html.parser')

print("=== PROGRESS ELEMENTS ===")
progress_elements = soup.find_all('progress')
print(f"Found {len(progress_elements)} progress elements")
for i, prog in enumerate(progress_elements[:20]):
    value = prog.get('value', '')
    max_val = prog.get('max', '')
    parent = prog.find_parent()
    parent_text = parent.get_text()[:100] if parent else ""
    print(f"{i+1}. value={value}, max={max_val}")
    print(f"   Parent text: {parent_text[:80]}...")
    print()

print("\n=== SEARCHING FOR VOTE PATTERNS ===")
# Look for patterns like "very weak" followed by numbers
html_text = resp.text
# Search for the specific patterns
patterns = [
    (r'very weak.*?(\d+)', 'very weak'),
    (r'weak.*?(\d+)', 'weak'),
    (r'moderate.*?(\d+)', 'moderate'),
    (r'long lasting.*?(\d+)', 'long lasting'),
    (r'eternal.*?(\d+)', 'eternal'),
    (r'intimate.*?(\d+)', 'intimate'),
    (r'strong.*?(\d+)', 'strong'),
    (r'enormous.*?(\d+)', 'enormous'),
]

for pattern, name in patterns:
    matches = re.findall(pattern, html_text, re.I)
    if matches:
        # Get the first reasonable number (3+ digits)
        for match in matches:
            if len(match) >= 3:
                print(f"{name}: {match}")
                break

