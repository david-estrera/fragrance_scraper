"""
Fragrantica Detail Scraper
Scrapes detailed information from individual perfume pages
"""

import cloudscraper
from bs4 import BeautifulSoup
import json
import csv
import time
import re
from typing import List, Dict, Optional
import logging

# Selenium imports (optional, for JavaScript-rendered content)
try:
    import undetected_chromedriver as uc
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.common.exceptions import TimeoutException, NoSuchElementException
    SELENIUM_AVAILABLE = True
    UC_AVAILABLE = True
except ImportError:
    try:
        from selenium import webdriver
        from selenium.webdriver.common.by import By
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC
        from selenium.common.exceptions import TimeoutException, NoSuchElementException
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.chrome.service import Service
        SELENIUM_AVAILABLE = True
        UC_AVAILABLE = False
    except ImportError:
        SELENIUM_AVAILABLE = False
        UC_AVAILABLE = False

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class FragranticaDetailScraper:
    """
    Scraper for extracting detailed information from Fragrantica perfume pages
    """
    
    BASE_URL = "https://www.fragrantica.com"
    
    def __init__(self, delay: float = 5.0, use_selenium: bool = False):
        """
        Initialize the detail scraper
        
        Args:
            delay: Delay between requests in seconds (to be respectful)
            use_selenium: Use Selenium to get JavaScript-rendered content (slower but captures votes/recommendations)
        """
        self.delay = delay
        self.use_selenium = use_selenium and SELENIUM_AVAILABLE
        if use_selenium and not SELENIUM_AVAILABLE:
            logger.warning("Selenium requested but not available. Install with: pip install selenium")
        # Use cloudscraper to bypass Cloudflare protection
        self.session = cloudscraper.create_scraper(
            browser={
                'browser': 'chrome',
                'platform': 'windows',
                'desktop': True
            }
        )
        self.perfumes = []
        self.scraped_urls = set()  # Track which URLs we've already scraped to avoid duplicates
        self.driver = None  # Persistent Selenium WebDriver (reused across requests)
        self._driver_requests = 0  # Track requests per driver session
        self._max_driver_requests = 50  # Recreate driver after this many requests
        self._rate_limit_cooldown = 0  # Extra delay after rate limiting
        self._consecutive_errors = 0  # Track consecutive failures
    
    def _create_driver(self):
        """Create a new Chrome driver instance"""
        if self.driver:
            try:
                self.driver.quit()
            except:
                pass
            self.driver = None
        
        if UC_AVAILABLE:
            options = uc.ChromeOptions()
            options.add_argument('--no-sandbox')
            options.add_argument('--disable-dev-shm-usage')
            options.add_argument('--disable-gpu')
            options.add_argument('--disable-extensions')
            
            logger.info("Creating Chrome driver (this may take a moment)...")
            self.driver = uc.Chrome(options=options)
            time.sleep(2)  # Wait for driver to be ready
            logger.info("Driver ready!")
        else:
            from selenium.webdriver.chrome.options import Options
            from selenium import webdriver
            
            chrome_options = Options()
            chrome_options.add_argument('--headless')
            chrome_options.add_argument('--no-sandbox')
            chrome_options.add_argument('--disable-dev-shm-usage')
            chrome_options.add_argument('--disable-gpu')
            
            self.driver = webdriver.Chrome(options=chrome_options)
            self.driver.set_page_load_timeout(60)
        
        self._driver_requests = 0
    
    def _ensure_driver(self):
        """Ensure driver exists and is healthy"""
        # Recreate driver periodically to avoid memory leaks
        if self._driver_requests >= self._max_driver_requests:
            logger.info(f"Recreating driver after {self._driver_requests} requests...")
            self._create_driver()
            return
        
        if self.driver is None:
            self._create_driver()
            return
        
        # Check if driver is still alive
        try:
            _ = self.driver.current_url
        except:
            logger.warning("Driver crashed, recreating...")
            self._create_driver()
    
    def close_driver(self):
        """Close the driver"""
        if self.driver:
            try:
                self.driver.quit()
            except:
                pass
            self.driver = None
    
    def get_page(self, url: str, max_retries: int = 3) -> Optional[BeautifulSoup]:
        """
        Fetch and parse a page with retry logic for rate limiting
        
        Args:
            url: URL to fetch
            max_retries: Maximum number of retry attempts for 429 errors
        
        Returns:
            BeautifulSoup object or None if failed
        """
        # Use Selenium if enabled (for JavaScript-rendered content)
        if self.use_selenium:
            return self._get_page_with_selenium(url)
        
        # Otherwise use cloudscraper
        for attempt in range(max_retries):
            try:
                time.sleep(self.delay)  # Delay before request
                response = self.session.get(url, timeout=30)  # Increased timeout
                
                # Handle 429 Too Many Requests with exponential backoff
                if response.status_code == 429:
                    retry_after = int(response.headers.get('Retry-After', 60))  # Default 60 seconds
                    wait_time = min(retry_after, 120)  # Cap at 2 minutes
                    if attempt < max_retries - 1:
                        logger.warning(f"Rate limited (429) for {url}. Waiting {wait_time}s before retry (attempt {attempt + 1}/{max_retries})...")
                        time.sleep(wait_time)
                        continue
                    else:
                        logger.error(f"Rate limited (429) for {url} after {max_retries} attempts. Skipping.")
                        time.sleep(wait_time)  # Still wait to avoid further rate limiting
                        return None
                
                response.raise_for_status()
                time.sleep(self.delay * 0.5)  # Small delay after request
                return BeautifulSoup(response.content, 'html.parser')
            except Exception as e:
                error_str = str(e)
                if "429" in error_str or "Too Many Requests" in error_str:
                    wait_time = 60 * (attempt + 1)  # Exponential backoff: 60s, 120s, 180s
                    if attempt < max_retries - 1:
                        logger.warning(f"Rate limited for {url}. Waiting {wait_time}s before retry (attempt {attempt + 1}/{max_retries})...")
                        time.sleep(wait_time)
                        continue
                    else:
                        logger.error(f"Rate limited for {url} after {max_retries} attempts. Skipping.")
                        time.sleep(wait_time)
                        return None
                else:
                    logger.error(f"Error fetching {url}: {e}")
                    # Add delay even on error to avoid hammering the server
                    time.sleep(self.delay)
                    if attempt < max_retries - 1:
                        continue
                    return None
        
        return None
    
    def _get_page_with_selenium(self, url: str, max_retries: int = 3) -> Optional[BeautifulSoup]:
        """Get page using persistent Chrome driver (much faster!)"""
        for attempt in range(max_retries):
            try:
                # Apply cooldown if we were rate limited
                if self._rate_limit_cooldown > 0:
                    logger.info(f"Rate limit cooldown: waiting {self._rate_limit_cooldown}s...")
                    time.sleep(self._rate_limit_cooldown)
                    self._rate_limit_cooldown = max(0, self._rate_limit_cooldown - 30)
                
                # Ensure we have a working driver
                self._ensure_driver()
                self._driver_requests += 1
                
                # Load page
                self.driver.get(url)
                
                # Wait for page load
                time.sleep(4)
                
                # Get page source
                page_source = self.driver.page_source
                
                # Check for rate limiting (429)
                if '429' in page_source or 'Too Many Requests' in page_source or 'rate limit' in page_source.lower():
                    wait_time = 60 * (attempt + 1)  # 60s, 120s, 180s
                    logger.warning(f"Rate limited (429)! Waiting {wait_time}s... (attempt {attempt + 1}/{max_retries})")
                    self._rate_limit_cooldown = 60  # Add cooldown for next requests
                    time.sleep(wait_time)
                    if attempt < max_retries - 1:
                        continue
                    return None
                
                # Check for Cloudflare challenge
                if 'Just a moment...' in page_source:
                    logger.warning("Cloudflare challenge, waiting...")
                    time.sleep(10)
                    page_source = self.driver.page_source
                
                # Validate page loaded
                if len(page_source) < 10000:
                    if attempt < max_retries - 1:
                        logger.warning(f"Page too small ({len(page_source)} chars), retrying...")
                        time.sleep(3)
                        continue
                    logger.warning(f"Page may not have loaded correctly")
                
                # Success - reset consecutive errors
                self._consecutive_errors = 0
                return BeautifulSoup(page_source, 'html.parser')
                
            except Exception as e:
                error_str = str(e).lower()
                # Driver crashed or window closed
                if 'no such window' in error_str or 'target window' in error_str or 'session' in error_str:
                    logger.warning(f"Driver crashed (attempt {attempt + 1}/{max_retries}), recreating...")
                    self._create_driver()
                    time.sleep(3)
                    if attempt < max_retries - 1:
                        continue
                else:
                    logger.error(f"Error loading page: {e}")
                    if attempt < max_retries - 1:
                        time.sleep(5)
                        continue
                return None
        
        return None
    
    def scrape_perfume_details(self, url: str) -> Optional[Dict]:
        """
        Scrape detailed information about a perfume
        
        Args:
            url: URL of the perfume detail page
        
        Returns:
            Dictionary with perfume data or None
        """
        soup = self.get_page(url)
        if not soup:
            return None
        
        try:
            perfume_data = {
                'url': url,
                'name': '',
                'brand': '',
                'image': '',  # Main perfume bottle image URL
                'year': '',
                'perfumer': '',
                'gender': '',
                'fragrance_family': '',
                'top_notes': [],
                'middle_notes': [],
                'base_notes': [],
                'description': '',
                'longevity': '',
                'sillage': '',
                'projection': '',
                'longevity_votes': {},  # e.g., {"very weak": 149, "weak": 220, "moderate": 2742, "long lasting": 10451, "eternal": 3938}
                'sillage_votes': {},  # e.g., {"intimate": 431, "moderate": 4524, "strong": 9861, "enormous": 2147}
                'projection_votes': {},  # Same structure
                'gender_votes': {},  # e.g., {"female": 186, "more female": 104, "unisex": 1768, "more male": 6990, "male": 8365}
                'season_recommendations': {},  # e.g., {"winter": 100, "spring": 28.5, "summer": 13.4, "fall": 78.2}
                'time_recommendations': {},  # e.g., {"day": 37.1, "night": 82.7}
                'price_range': '',
                'rating': '',
                'votes': ''
            }
            
            # Extract brand first - look for designer links
            brand_elem = soup.find('a', href=re.compile(r'/designers/[^/]+\.html'))
            if brand_elem:
                perfume_data['brand'] = brand_elem.get_text(strip=True)
            else:
                # Alternative: look in breadcrumbs or header
                brand_elem = soup.find('a', href=re.compile(r'/brand/'))
                if brand_elem:
                    perfume_data['brand'] = brand_elem.get_text(strip=True)
                else:
                    # Try to extract brand from URL
                    url_match = re.search(r'/perfume/([^/]+)/', url)
                    if url_match:
                        brand_from_url = url_match.group(1).replace('-', ' ')
                        perfume_data['brand'] = brand_from_url
            
            # Extract name - look for specific perfume name elements
            # First try to find the perfume name span/div which usually has the clean name
            name_elem = None
            
            # Extract name from URL first (most reliable)
            # URL format: /perfume/Brand-Name/Perfume-Name-12345.html
            url_name_match = re.search(r'/perfume/[^/]+/([^/]+)-\d+\.html', url)
            if url_name_match:
                # Convert URL slug to proper name (replace hyphens with spaces)
                perfume_data['name'] = url_name_match.group(1).replace('-', ' ')
            
            # Fallback: Try finding from main title if URL extraction didn't work
            if not perfume_data['name']:
                main_title = soup.find('h1')
                if main_title:
                    # The H1 often contains brand + name, try to extract just the name
                    full_text = main_title.get_text(strip=True)
                    # Remove common suffixes like "for women and men", "for women", "for men"
                    name_text = re.sub(r'\s+for\s+(women\s+and\s+men|women|men|unisex).*$', '', full_text, flags=re.I)
                    # Remove "perfume" suffix
                    name_text = re.sub(r'\s+perfume\s*$', '', name_text, flags=re.I)
                    # If brand is in the name, remove it
                    if perfume_data['brand']:
                        brand_pattern = re.escape(perfume_data['brand'])
                        name_text = re.sub(rf'\s*{brand_pattern}\s*', ' ', name_text, flags=re.I).strip()
                    perfume_data['name'] = name_text.strip()
            
            # Extract main perfume image
            # Look for the main bottle image (usually in perfume-thumbs folder)
            img_elem = soup.find('img', src=re.compile(r'perfume-thumbs/.*\.jpg'))
            if img_elem:
                perfume_data['image'] = img_elem.get('src', '')
            else:
                # Fallback: look for any mdimg perfume image
                img_elem = soup.find('img', src=re.compile(r'fimgs\.net/mdimg/.*perfume.*\.jpg'))
                if img_elem:
                    perfume_data['image'] = img_elem.get('src', '')
            
            # Extract description from main text
            # Look for the main description paragraph
            desc_pattern = re.compile(r'is a .+? fragrance for .+?\.', re.DOTALL)
            main_text = soup.get_text()
            desc_match = desc_pattern.search(main_text)
            if desc_match:
                desc_text = desc_match.group()
                # Extract fragrance family and gender from description
                family_match = re.search(r'is a ([^.]+) fragrance', desc_text, re.I)
                if family_match:
                    perfume_data['fragrance_family'] = family_match.group(1).strip()
                
                gender_match = re.search(r'fragrance for (men|women|unisex)', desc_text, re.I)
                if gender_match:
                    perfume_data['gender'] = gender_match.group(1).strip()
                
                perfume_data['description'] = desc_text.strip()
            
            # Extract year from description text
            year_match = re.search(r'launched in (\d{4})', main_text, re.I)
            if year_match:
                perfume_data['year'] = year_match.group(1)
            
            # Extract perfumer from description text
            perfumer_match = re.search(r'nose behind this fragrance is ([^.]+)', main_text, re.I)
            if perfumer_match:
                perfume_data['perfumer'] = perfumer_match.group(1).strip()
            
            # Extract notes from description text (fallback)
            notes_match = re.search(r'Top notes are ([^;]+); middle notes are ([^;]+); base notes are ([^.]+)', main_text, re.I)
            if notes_match:
                top_notes_text = notes_match.group(1).strip()
                middle_notes_text = notes_match.group(2).strip()
                base_notes_text = notes_match.group(3).strip()
                
                # Split by comma and "and", then clean
                def split_notes(text):
                    # Replace " and " with comma, then split
                    text = re.sub(r'\s+and\s+', ', ', text)
                    return [n.strip() for n in text.split(',') if n.strip()]
                
                perfume_data['top_notes'] = split_notes(top_notes_text)
                perfume_data['middle_notes'] = split_notes(middle_notes_text)
                perfume_data['base_notes'] = split_notes(base_notes_text)
            
            # Extract notes from pyramid-level elements (more reliable)
            # Look for pyramid-level elements with notes attribute
            # Note names are in the URL like /notes/Cinnamon-65.html, extract "Cinnamon"
            def extract_note_name(link):
                """Extract note name from link - try text first, then URL, then title"""
                # Try text content first
                text = link.get_text(strip=True)
                if text:
                    return text
                # Extract from URL: /notes/Cinnamon-65.html -> Cinnamon
                href = link.get('href', '')
                if href:
                    url_match = re.search(r'/notes/([^-]+)', href)
                    if url_match:
                        note_name = url_match.group(1).replace('-', ' ')
                        return note_name
                # Try title attribute
                title = link.get('title', '')
                if title:
                    return title
                return None
            
            top_notes_pyramid = soup.find('pyramid-level', {'notes': 'top'})
            if top_notes_pyramid:
                top_note_links = top_notes_pyramid.find_all('a', href=re.compile(r'/notes/'))
                if top_note_links:
                    top_notes = [extract_note_name(link) for link in top_note_links]
                    perfume_data['top_notes'] = [n for n in top_notes if n]  # Filter out None
            
            middle_notes_pyramid = soup.find('pyramid-level', {'notes': 'middle'})
            if middle_notes_pyramid:
                middle_note_links = middle_notes_pyramid.find_all('a', href=re.compile(r'/notes/'))
                if middle_note_links:
                    middle_notes = [extract_note_name(link) for link in middle_note_links]
                    perfume_data['middle_notes'] = [n for n in middle_notes if n]  # Filter out None
            
            base_notes_pyramid = soup.find('pyramid-level', {'notes': 'base'})
            if base_notes_pyramid:
                base_note_links = base_notes_pyramid.find_all('a', href=re.compile(r'/notes/'))
                if base_note_links:
                    base_notes = [extract_note_name(link) for link in base_note_links]
                    perfume_data['base_notes'] = [n for n in base_notes if n]  # Filter out None
            
            # Try to find notes in the typical Fragrantica structure (if pyramid-level didn't work)
            if not perfume_data['top_notes']:
                top_section = soup.find('div', {'id': re.compile(r'top', re.I)}) or \
                             soup.find('div', class_=re.compile(r'top.*note', re.I))
                if top_section:
                    top_notes = top_section.find_all('a', href=re.compile(r'/notes/'))
                    perfume_data['top_notes'] = [note.get_text(strip=True) for note in top_notes]
            
            if not perfume_data['middle_notes']:
                middle_section = soup.find('div', {'id': re.compile(r'middle|heart', re.I)}) or \
                               soup.find('div', class_=re.compile(r'middle.*note|heart.*note', re.I))
                if middle_section:
                    middle_notes = middle_section.find_all('a', href=re.compile(r'/notes/'))
                    perfume_data['middle_notes'] = [note.get_text(strip=True) for note in middle_notes]
            
            if not perfume_data['base_notes']:
                base_section = soup.find('div', {'id': re.compile(r'base', re.I)}) or \
                              soup.find('div', class_=re.compile(r'base.*note', re.I))
                if base_section:
                    base_notes = base_section.find_all('a', href=re.compile(r'/notes/'))
                    perfume_data['base_notes'] = [note.get_text(strip=True) for note in base_notes]
            
            # Extract rating - look for rating elements
            rating_elem = soup.find('span', class_=re.compile(r'rating|score', re.I)) or \
                         soup.find('div', class_=re.compile(r'rating', re.I))
            if rating_elem:
                rating_text = rating_elem.get_text(strip=True)
                # Extract numeric rating
                rating_match = re.search(r'(\d+\.?\d*)', rating_text)
                if rating_match:
                    perfume_data['rating'] = rating_match.group(1)
            
            # Extract votes
            votes_elem = soup.find('span', class_=re.compile(r'votes|reviews', re.I)) or \
                        soup.find(string=re.compile(r'\d+\s*(votes|reviews)', re.I))
            if votes_elem:
                votes_text = votes_elem if isinstance(votes_elem, str) else votes_elem.get_text(strip=True)
                votes_match = re.search(r'(\d+)', votes_text)
                if votes_match:
                    perfume_data['votes'] = votes_match.group(1)
            
            # Extract longevity, sillage, and projection - look for actual values, not voting data
            main_text_for_metrics = soup.get_text()
            
            # Extract longevity - look for patterns like "12+ hour longevity" or "Exceptional 12+ hour longevity"
            longevity_patterns = [
                r'(\d+\+?\s*hour[s]?\s+longevity)',
                r'(Exceptional\s+\d+\+?\s*hour\s+longevity)',
                r'(longevity[:\s]+(\d+\.?\d*)\s*(?:hour|hr))',
            ]
            for pattern in longevity_patterns:
                longevity_match = re.search(pattern, main_text_for_metrics, re.I)
                if longevity_match:
                    perfume_data['longevity'] = longevity_match.group(0).strip()
                    break
            
            # Extract sillage - look for actual rating value, not voting data
            sillage_patterns = [
                r'(Perfume\s+sillage[:\s]+(\d+\.?\d*)\s*out\s*of\s*(\d+))',
                r'(sillage[:\s]+(\d+\.?\d*)\s*out\s*of\s*(\d+))',
            ]
            for pattern in sillage_patterns:
                sillage_match = re.search(pattern, main_text_for_metrics, re.I)
                if sillage_match:
                    perfume_data['sillage'] = sillage_match.group(0).strip()
                    break
            
            # Extract projection - look for actual rating value, not review text
            # Try to find projection-rating element first
            projection_elem = soup.find('projection-rating')
            if projection_elem:
                projection_text = projection_elem.get_text(strip=True)
                if projection_text:
                    perfume_data['projection'] = projection_text
            else:
                # Look for patterns like "projection: X out of Y" or similar
                projection_patterns = [
                    r'(Perfume\s+projection[:\s]+(\d+\.?\d*)\s*out\s*of\s*(\d+))',
                    r'(projection[:\s]+(\d+\.?\d*)\s*out\s*of\s*(\d+))',
                    r'(Powerful[^.]*projection[^.]*)',
                    r'([^.]*room-filling\s+projection[^.]*)',
                ]
                for pattern in projection_patterns:
                    projection_match = re.search(pattern, main_text_for_metrics, re.I)
                    if projection_match:
                        # Only take short matches to avoid review text
                        match_text = projection_match.group(0).strip()
                        if len(match_text) < 100:  # Avoid long review text
                            perfume_data['projection'] = match_text
                            break
            
            # Extract voting data for longevity, sillage, and projection
            # Look for vote-button-name and vote-button-legend elements
            # The structure has div.grid-x with vote-button-name and vote-button-legend spans
            
            def extract_votes_simple(category_keywords, vote_dict):
                """Extract votes by finding matching keywords in all grid-x vote rows"""
                all_grid_x = soup.find_all('div', class_='grid-x')
                for row in all_grid_x:
                    name_elem = row.find('span', class_='vote-button-name')
                    legend_elem = row.find('span', class_='vote-button-legend')
                    if name_elem and legend_elem:
                        vote_name = name_elem.get_text(strip=True).lower()
                        vote_count_text = legend_elem.get_text(strip=True)
                        
                        # Check if this vote name matches any of our category keywords
                        for keyword in category_keywords:
                            if vote_name == keyword:  # Exact match only
                                vote_count = vote_count_text.replace(',', '').strip()
                                if vote_count.isdigit() and len(vote_count) >= 2:
                                    vote_dict[vote_name] = int(vote_count)
                                break
            
            # Extract votes with specific category keywords
            # Longevity keywords: very weak, weak, moderate, long lasting, eternal
            extract_votes_simple(['very weak', 'weak', 'eternal'], perfume_data['longevity_votes'])
            # Also add 'moderate' and 'long lasting' if they exist - need special handling
            # since 'moderate' appears in multiple sections
            
            # Sillage keywords: intimate, moderate, strong, enormous
            extract_votes_simple(['intimate'], perfume_data['sillage_votes'])
            
            # Gender keywords: female, more female, unisex, more male, male
            extract_votes_simple(['female', 'more female', 'unisex', 'more male', 'male'], perfume_data['gender_votes'])
            
            # Now handle 'moderate', 'strong', 'enormous' which appear in multiple sections
            # We need to look at the context to determine which section they belong to
            # Based on page structure: after longevity votes come sillage votes
            all_grid_x = soup.find_all('div', class_='grid-x')
            longevity_keywords = ['very weak', 'weak', 'moderate', 'long lasting', 'eternal']
            sillage_keywords = ['intimate', 'moderate', 'strong', 'enormous']
            
            # Track section by position
            current_section = None
            for row in all_grid_x:
                name_elem = row.find('span', class_='vote-button-name')
                legend_elem = row.find('span', class_='vote-button-legend')
                if name_elem and legend_elem:
                    vote_name = name_elem.get_text(strip=True).lower()
                    vote_count_text = legend_elem.get_text(strip=True).replace(',', '').strip()
                    
                    if not vote_count_text.isdigit() or len(vote_count_text) < 2:
                        continue
                    
                    vote_count = int(vote_count_text)
                    
                    # Determine section based on keyword
                    if vote_name == 'very weak':
                        current_section = 'longevity'
                    elif vote_name == 'intimate':
                        current_section = 'sillage'
                    elif vote_name == 'female':
                        current_section = 'gender'
                    
                    # Assign to appropriate dict based on section
                    if current_section == 'longevity' and vote_name in longevity_keywords:
                        perfume_data['longevity_votes'][vote_name] = vote_count
                    elif current_section == 'sillage' and vote_name in sillage_keywords:
                        perfume_data['sillage_votes'][vote_name] = vote_count
            
            # Extract season and time recommendations
            # Look for divs with 'index' attribute which contain the season/time sections
            season_elements = soup.find_all('div', {'index': True})
            for elem in season_elements:
                legend_elem = elem.find('span', class_='vote-button-legend')
                if legend_elem:
                    category_name = legend_elem.get_text(strip=True).lower()
                    # Find progress bar container
                    progress_div = elem.find('div', class_='voting-small-chart-size')
                    if progress_div:
                        # Find ALL divs with width style
                        all_width_divs = progress_div.find_all('div', style=lambda value: value and 'width:' in str(value))
                        # The SECOND div contains the actual percentage (first is container at 100%)
                        if len(all_width_divs) >= 2:
                            style = all_width_divs[1].get('style', '')
                            width_match = re.search(r'width:\s*(\d+\.?\d*)%', style)
                            if width_match:
                                percentage = round(float(width_match.group(1)), 1)
                                if category_name in ['winter', 'spring', 'summer', 'fall', 'autumn']:
                                    perfume_data['season_recommendations'][category_name] = percentage
                                elif category_name in ['day', 'night']:
                                    perfume_data['time_recommendations'][category_name] = percentage
            
            logger.info(f"Scraped: {perfume_data['name']} by {perfume_data['brand']}")
            return perfume_data
            
        except Exception as e:
            logger.error(f"Error scraping {url}: {e}")
            import traceback
            logger.debug(traceback.format_exc())
            return None
    
    def load_existing_data(self, filename: str = 'fragrantica_perfumes.json'):
        """Load existing scraped data to avoid duplicates on restart"""
        import os
        filepath = os.path.abspath(filename)
        
        if os.path.exists(filepath):
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    existing_perfumes = json.load(f)
                    if existing_perfumes:
                        self.perfumes = existing_perfumes
                        # Track which URLs we've already scraped
                        self.scraped_urls = {p.get('url', '') for p in existing_perfumes if p.get('url')}
                        logger.info(f"Loaded {len(self.perfumes)} existing perfumes from {filepath}")
                        logger.info(f"Will skip {len(self.scraped_urls)} already scraped URLs")
                        return True
            except Exception as e:
                logger.warning(f"Could not load existing data from {filepath}: {e}")
        return False
    
    def save_to_json(self, filename: str = 'fragrantica_perfumes.json', silent: bool = False):
        """Save scraped data to JSON file"""
        if not self.perfumes:
            return
        
        try:
            import os
            filepath = os.path.abspath(filename)
            
            # Remove duplicates by URL before saving
            seen_urls = set()
            unique_perfumes = []
            for perfume in self.perfumes:
                url = perfume.get('url', '')
                if url and url not in seen_urls:
                    seen_urls.add(url)
                    unique_perfumes.append(perfume)
            
            # Only update if we have unique perfumes
            if len(unique_perfumes) != len(self.perfumes):
                logger.debug(f"Removed {len(self.perfumes) - len(unique_perfumes)} duplicate perfumes before saving JSON")
                self.perfumes = unique_perfumes
            
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(unique_perfumes, f, indent=2, ensure_ascii=False)
            
            if not silent:
                logger.info(f"Saved {len(unique_perfumes)} perfumes to {filepath}")
                print(f"[OK] JSON file saved: {filepath}")
            else:
                logger.debug(f"Incrementally saved {len(unique_perfumes)} perfumes to {filepath}")
        except Exception as e:
            logger.error(f"Error saving JSON file: {e}")
            if not silent:
                print(f"[ERROR] Error saving JSON file: {e}")
            raise
    
    def save_to_csv(self, filename: str = 'fragrantica_perfumes.csv', silent: bool = False):
        """Save scraped data to CSV file"""
        try:
            import os
            filepath = os.path.abspath(filename)
            fieldnames = [
                'name', 'brand', 'image', 'year', 'perfumer', 'gender', 'fragrance_family',
                'top_notes', 'middle_notes', 'base_notes', 'description',
                'longevity', 'sillage', 'projection',
                'longevity_votes', 'sillage_votes', 'projection_votes', 'gender_votes',
                'season_recommendations', 'time_recommendations',
                'price_range', 'rating', 'votes', 'url'
            ]
            
            if not self.perfumes:
                # Create empty file with headers
                with open(filepath, 'w', newline='', encoding='utf-8') as f:
                    writer = csv.DictWriter(f, fieldnames=fieldnames)
                    writer.writeheader()
                if not silent:
                    logger.info(f"Created empty CSV file with headers: {filepath}")
                return
            
            # Remove duplicates by URL before saving
            seen_urls = set()
            unique_perfumes = []
            for perfume in self.perfumes:
                url = perfume.get('url', '')
                if url and url not in seen_urls:
                    seen_urls.add(url)
                    unique_perfumes.append(perfume)
            
            # Only update if we have unique perfumes
            if len(unique_perfumes) != len(self.perfumes):
                logger.debug(f"Removed {len(self.perfumes) - len(unique_perfumes)} duplicate perfumes before saving CSV")
                self.perfumes = unique_perfumes
            
            with open(filepath, 'w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                
                for perfume in unique_perfumes:
                    row = perfume.copy()
                    # Convert lists to strings for CSV
                    row['top_notes'] = ', '.join(row['top_notes']) if row.get('top_notes') and isinstance(row['top_notes'], list) else (row.get('top_notes') or '')
                    row['middle_notes'] = ', '.join(row['middle_notes']) if row.get('middle_notes') and isinstance(row['middle_notes'], list) else (row.get('middle_notes') or '')
                    row['base_notes'] = ', '.join(row['base_notes']) if row.get('base_notes') and isinstance(row['base_notes'], list) else (row.get('base_notes') or '')
                    # Convert dictionaries to JSON strings for CSV
                    row['longevity_votes'] = json.dumps(row.get('longevity_votes', {})) if row.get('longevity_votes') else ''
                    row['sillage_votes'] = json.dumps(row.get('sillage_votes', {})) if row.get('sillage_votes') else ''
                    row['projection_votes'] = json.dumps(row.get('projection_votes', {})) if row.get('projection_votes') else ''
                    row['gender_votes'] = json.dumps(row.get('gender_votes', {})) if row.get('gender_votes') else ''
                    row['season_recommendations'] = json.dumps(row.get('season_recommendations', {})) if row.get('season_recommendations') else ''
                    row['time_recommendations'] = json.dumps(row.get('time_recommendations', {})) if row.get('time_recommendations') else ''
                    writer.writerow(row)
            
            if not silent:
                logger.info(f"Saved {len(unique_perfumes)} perfumes to {filepath}")
                print(f"[OK] CSV file saved: {filepath}")
            else:
                logger.debug(f"Incrementally saved {len(unique_perfumes)} perfumes to {filepath}")
        except Exception as e:
            logger.error(f"Error saving CSV file: {e}")
            if not silent:
                print(f"[ERROR] Error saving CSV file: {e}")
            raise
    
    def scrape_urls_from_file(self, urls_file: str, max_perfumes: Optional[int] = None):
        """
        Scrape details from URLs listed in a file
        
        Args:
            urls_file: Path to file containing URLs (one per line)
            max_perfumes: Maximum number of perfumes to scrape
        """
        import os
        
        if not os.path.exists(urls_file):
            logger.error(f"URLs file not found: {urls_file}")
            return
        
        # Load existing data to avoid duplicates
        self.load_existing_data()
        
        # Read URLs from file
        urls = []
        with open(urls_file, 'r', encoding='utf-8') as f:
            for line in f:
                url = line.strip()
                if url and url.startswith('http'):
                    urls.append(url)
        
        logger.info(f"Loaded {len(urls)} URLs from {urls_file}")
        
        if max_perfumes:
            urls = urls[:max_perfumes]
        
        # Filter out already scraped URLs
        urls_to_scrape = [url for url in urls if url not in self.scraped_urls]
        logger.info(f"Will scrape {len(urls_to_scrape)} new perfumes (skipping {len(urls) - len(urls_to_scrape)} already scraped)")
        
        # Scrape each URL
        start_time = time.time()
        success_count = 0
        fail_count = 0
        
        for i, url in enumerate(urls_to_scrape, 1):
            if url in self.scraped_urls:
                continue
            
            # Calculate ETA
            elapsed = time.time() - start_time
            if success_count + fail_count > 0:
                avg_time = elapsed / (success_count + fail_count)
                remaining = len(urls_to_scrape) - i + 1
                eta_mins = (remaining * avg_time) / 60
                eta_str = f" | ETA: {eta_mins:.0f}m" if eta_mins > 1 else ""
            else:
                eta_str = ""
            
            logger.info(f"[{i}/{len(urls_to_scrape)}] Scraping: {url.split('/')[-1].replace('.html', '')}{eta_str}")
            
            perfume_data = self.scrape_perfume_details(url)
            
            if perfume_data:
                self.perfumes.append(perfume_data)
                self.scraped_urls.add(url)
                success_count += 1
                self._consecutive_errors = 0
                
                # Save incrementally
                try:
                    self.save_to_json(silent=True)
                    self.save_to_csv(silent=True)
                except Exception as e:
                    logger.warning(f"Error saving: {e}")
            else:
                fail_count += 1
                self._consecutive_errors += 1
                logger.warning(f"Failed: {url.split('/')[-1]}")
                
                # If too many consecutive failures, increase delay
                if self._consecutive_errors >= 3:
                    extra_wait = min(60, self._consecutive_errors * 10)
                    logger.warning(f"{self._consecutive_errors} consecutive failures, waiting {extra_wait}s...")
                    time.sleep(extra_wait)
            
            # Delay between requests (randomized to look more human)
            import random
            wait = self.delay + random.uniform(1, 3)
            time.sleep(wait)
        
        logger.info(f"Scraping complete! Collected {len(self.perfumes)} perfumes")


def main():
    """Main function to run the detail scraper"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Scrape detailed information from Fragrantica perfume pages')
    parser.add_argument('--urls-file', type=str, default='perfume_urls.txt',
                       help='File containing perfume URLs (one per line, default: perfume_urls.txt)')
    parser.add_argument('--max-perfumes', type=int, default=None,
                       help='Maximum number of perfumes to scrape (None for all)')
    parser.add_argument('--delay', type=float, default=5.0,
                       help='Delay between requests in seconds (default: 3.0)')
    parser.add_argument('--use-selenium', action='store_true',
                       help='Use Selenium to capture JavaScript-rendered content (slower but gets votes/recommendations)')
    
    args = parser.parse_args()
    
    scraper = FragranticaDetailScraper(delay=args.delay, use_selenium=args.use_selenium)
    
    try:
        scraper.scrape_urls_from_file(args.urls_file, max_perfumes=args.max_perfumes)
        
        # Final save
        if scraper.perfumes:
            print(f"\n[SUCCESS] Scraping complete! Collected {len(scraper.perfumes)} perfumes")
            print("(Files are saved incrementally, so all progress is preserved)")
            import os
            print("Final data saved to:")
            print(f"  - {os.path.abspath('fragrantica_perfumes.json')}")
            print(f"  - {os.path.abspath('fragrantica_perfumes.csv')}")
        else:
            print("\n[WARNING] No perfumes were scraped. Files were not created.")
    except KeyboardInterrupt:
        print("\n\n[WARNING] Scraping interrupted by user (Ctrl+C)")
        if scraper.perfumes:
            print(f"Progress saved! Collected {len(scraper.perfumes)} perfumes so far.")
            print("(Files are saved incrementally, so all progress is preserved)")
    except Exception as e:
        logger.error(f"Error during scraping: {e}")
        print(f"\n[ERROR] Error: {e}")
        if scraper.perfumes:
            print(f"Progress saved! Collected {len(scraper.perfumes)} perfumes before error.")
        raise
    finally:
        # Always close the driver
        scraper.close_driver()


if __name__ == "__main__":
    main()

