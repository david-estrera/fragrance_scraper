"""
Fragrantica Perfume Scraper
Scrapes perfume data from Fragrantica.com
"""

import cloudscraper
from bs4 import BeautifulSoup
import json
import csv
import time
import re
import random
from urllib.parse import urljoin, urlparse
from typing import List, Dict, Optional
import logging

# Selenium imports (optional, only for search page with "Show more" button)
try:
    from selenium import webdriver
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.common.exceptions import TimeoutException, NoSuchElementException
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.chrome.service import Service
    SELENIUM_AVAILABLE = True
except ImportError:
    SELENIUM_AVAILABLE = False
    Options = None
    Service = None

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class FragranticaScraper:
    """Scraper for Fragrantica perfume database"""
    
    BASE_URL = "https://www.fragrantica.com"
    SEARCH_URL = "https://www.fragrantica.com/search/"
    
    def __init__(self, delay: float = 1.0, use_selenium: bool = True, max_show_more_clicks: Optional[int] = None):
        """
        Initialize the scraper
        
        Args:
            delay: Delay between requests in seconds (to be respectful)
            use_selenium: Use Selenium for search page with "Show more" button (default: True)
            max_show_more_clicks: Maximum number of times to click "Show more" button (None = unlimited, default: None)
        """
        self.delay = delay
        self.use_selenium = use_selenium and SELENIUM_AVAILABLE
        self.max_show_more_clicks = max_show_more_clicks
        if self.use_selenium and not SELENIUM_AVAILABLE:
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
        self.driver = None  # Selenium WebDriver
        
    def get_page(self, url: str, max_retries: int = 3) -> Optional[BeautifulSoup]:
        """
        Fetch and parse a page with retry logic for rate limiting
        
        Args:
            url: URL to fetch
            max_retries: Maximum number of retry attempts for 429 errors
        
        Returns:
            BeautifulSoup object or None if failed
        """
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
    
    def get_perfume_list_urls(self, max_pages: Optional[int] = None) -> List[str]:
        """
        Get URLs for all perfume list pages
        
        Args:
            max_pages: Maximum number of pages to scrape (None for all)
        
        Returns:
            List of URLs
        """
        urls = []
        page = 1
        
        logger.info("Discovering perfume list pages...")
        
        # Start with homepage to get initial perfumes
        soup = self.get_page(self.BASE_URL)
        if soup:
            perfume_links = soup.find_all('a', href=re.compile(r'/perfume/'))
            if perfume_links:
                logger.info(f"Found homepage with {len(perfume_links)} perfumes")
                urls.append(self.BASE_URL)
        
        # Try paginated URLs on homepage (skip /perfumes/ URLs as they return 404)
        # Only check homepage pagination since that's what works
        page = 1
        while True:
            if max_pages and page > max_pages:
                break
                
            # Only try homepage pagination (we know /perfumes/ URLs don't work)
            url = f"{self.BASE_URL}/?page={page}"
            soup = self.get_page(url)
            
            if not soup:
                break
            
            # Check if page has perfumes
            perfume_links = soup.find_all('a', href=re.compile(r'/perfume/'))
            
            if perfume_links:
                logger.info(f"Found page {page} at {url} with {len(perfume_links)} perfumes")
                urls.append(url)
                page += 1
            else:
                logger.info(f"No more perfumes found at page {page}")
                break
            
        return urls if urls else [self.BASE_URL]  # Fallback to homepage
    
    def extract_perfumes_from_search_page(self, soup: BeautifulSoup) -> List[str]:
        """
        Extract individual perfume URLs from search results page
        
        Args:
            soup: BeautifulSoup object of the search page
        
        Returns:
            List of perfume detail page URLs
        """
        perfume_urls = []
        seen_urls = set()
        
        # Find all perfume links - search page uses href="/perfume/Brand/Name-ID.html"
        perfume_links = soup.find_all('a', href=re.compile(r'/perfume/[^/]+/[^/]+\.html'))
        
        for link in perfume_links:
            href = link.get('href')
            if href:
                # Clean up the URL
                href = href.split('#')[0]  # Remove anchors
                href = href.split('?')[0]  # Remove query params
                
                # Make sure it's a full URL
                if href.startswith('/'):
                    full_url = urljoin(self.BASE_URL, href)
                else:
                    full_url = href
                
                # Normalize URL (remove trailing slash, etc.)
                full_url = full_url.rstrip('/')
                
                # Verify it's a perfume URL format
                if '/perfume/' in full_url and full_url.endswith('.html'):
                    if full_url not in seen_urls:
                        seen_urls.add(full_url)
                        perfume_urls.append(full_url)
        
        return perfume_urls
    
    def extract_perfumes_with_selenium(self, max_perfumes: Optional[int] = None) -> List[str]:
        """
        Extract perfume URLs from search page using Selenium to click "Show more" button
        
        Args:
            max_perfumes: Maximum number of perfumes to extract
        
        Returns:
            List of perfume URLs
        """
        perfume_urls = []
        seen_urls = set()
        
        try:
            # Initialize Selenium WebDriver
            chrome_options = Options()
            chrome_options.add_argument('--headless')  # Run in background
            chrome_options.add_argument('--no-sandbox')
            chrome_options.add_argument('--disable-dev-shm-usage')
            chrome_options.add_argument('--disable-gpu')
            chrome_options.add_argument('--disable-blink-features=AutomationControlled')
            chrome_options.add_argument('user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
            chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
            chrome_options.add_experimental_option('useAutomationExtension', False)
            # Increase timeouts to handle slow pages
            chrome_options.add_argument('--page-load-strategy=eager')  # Don't wait for all resources
            chrome_options.set_capability('pageLoadStrategy', 'eager')
            
            # Try to use webdriver-manager if available, otherwise use system ChromeDriver
            try:
                from webdriver_manager.chrome import ChromeDriverManager
                service = Service(ChromeDriverManager().install())
                self.driver = webdriver.Chrome(service=service, options=chrome_options)
                # Set timeouts
                self.driver.set_page_load_timeout(60)  # 1 minute for page load
                self.driver.implicitly_wait(5)  # 5 seconds implicit wait
                logger.info("Selenium WebDriver initialized with webdriver-manager (timeouts: 60s page load, 5s implicit)")
            except (ImportError, NameError):
                # Fallback to system ChromeDriver
                self.driver = webdriver.Chrome(options=chrome_options)
                # Set timeouts
                self.driver.set_page_load_timeout(60)  # 1 minute for page load
                self.driver.implicitly_wait(5)  # 5 seconds implicit wait
                logger.info("Selenium WebDriver initialized (using system ChromeDriver, timeouts: 60s page load, 5s implicit)")
            
            # Load search page
            logger.info(f"Loading search page: {self.SEARCH_URL}")
            try:
                self.driver.get(self.SEARCH_URL)
                logger.info("Page GET request completed")
            except Exception as get_error:
                logger.error(f"Error loading page: {type(get_error).__name__}: {get_error}")
                raise
            
            # Wait for page to be fully loaded (wait for document.readyState)
            try:
                logger.info("Waiting for page to be fully loaded (max 30s)...")
                WebDriverWait(self.driver, 30).until(
                    lambda driver: driver.execute_script("return document.readyState") == "complete"
                )
                logger.info("Page readyState is complete")
            except TimeoutException:
                logger.warning("Page did not fully load within 30 seconds, but continuing anyway...")
            except Exception as wait_error:
                logger.warning(f"Error waiting for page load: {wait_error}, continuing anyway...")
            
            logger.info(f"Waiting {self.delay * 2}s for JavaScript to initialize...")
            time.sleep(self.delay * 2)  # Wait for JavaScript/Vue.js to initialize
            
            # Extract initial perfume URLs before trying to click
            logger.info("Extracting initial perfume URLs from page...")
            initial_urls = self._extract_perfume_urls_from_selenium()
            for url in initial_urls:
                if url not in seen_urls:
                    seen_urls.add(url)
                    perfume_urls.append(url)
            logger.info(f"Found {len(perfume_urls)} perfume URLs initially on page")
            
            # Click "Show more" button multiple times to load all perfumes
            # Use max_show_more_clicks if set, otherwise use a high safety limit
            max_clicks = self.max_show_more_clicks if self.max_show_more_clicks is not None else 200
            if self.max_show_more_clicks is not None:
                logger.info(f"Will click 'Show more' button at most {max_clicks} times")
            else:
                logger.info(f"Will click 'Show more' button until no more perfumes are loaded (max {max_clicks} clicks)")
            click_count = 0
            last_count = 0
            no_change_count = 0
            
            while click_count < max_clicks:
                # Check if we have enough perfumes
                if max_perfumes and len(perfume_urls) >= max_perfumes:
                    logger.info(f"Reached max_perfumes limit ({max_perfumes}), stopping")
                    break
                
                # Extract current perfume URLs from the page
                logger.info(f"Extracting perfume URLs from page (attempt {click_count + 1})...")
                current_urls = self._extract_perfume_urls_from_selenium()
                for url in current_urls:
                    if url not in seen_urls:
                        seen_urls.add(url)
                        perfume_urls.append(url)
                
                # Check if we got new perfumes
                if len(perfume_urls) == last_count:
                    no_change_count += 1
                    if no_change_count >= 3:  # No new perfumes after 3 clicks
                        logger.info("No new perfumes loaded, stopping 'Show more' clicks")
                        break
                else:
                    no_change_count = 0
                    logger.info(f"Loaded {len(perfume_urls)} perfume URLs so far (clicked {click_count} times)")
                
                last_count = len(perfume_urls)
                
                # Add randomized delay before attempting to click (between 3-5 seconds)
                # This makes the scraper behavior more human-like
                wait_time = random.uniform(3.0, 5.0)
                logger.info(f"Waiting {wait_time:.2f}s before attempting to click 'Show more' button...")
                time.sleep(wait_time)
                
                # Try to find and click the "Show more" button
                # The button is dynamically generated, so we need to wait for it
                button_found = False
                try:
                    logger.info("Looking for 'Show more' button...")
                    # Wait for button to appear (it's dynamically generated)
                    # Reduced timeout per selector to fail faster (5 seconds instead of 15)
                    wait = WebDriverWait(self.driver, 5)
                    
                    # Try multiple selectors for the button
                    # Based on actual HTML: <div class="text-center mt-8"><button ... fdprocessedid="g42t8j">Show more results</button></div>
                    # Prioritize text-based selectors to avoid matching wrong buttons (like FILTER)
                    button_selectors = [
                        # Try by exact text match first (most reliable)
                        '//button[normalize-space(text())="Show more results"]',
                        '//button[contains(text(), "Show more results")]',
                        '//button[contains(text(), "show more results")]',
                        # Try by parent div class (specific to this button)
                        'div.text-center.mt-8 button',
                        'div.text-center button',
                        # Try by button text (broader match)
                        '//button[contains(text(), "Show more")]',
                        '//button[contains(text(), "show more")]',
                        # Try by button classes (specific gradient button)
                        'button.bg-gradient-to-r',
                        # Try by fdprocessedid (it may vary, but we'll check text after)
                        'button[fdprocessedid]',
                        # Fallback selectors (we'll check text after)
                        '//*[contains(text(), "Show more results")]',
                        '//*[contains(text(), "Show more")]',
                    ]
                    
                    button = None
                    for i, selector in enumerate(button_selectors, 1):
                        try:
                            logger.debug(f"Trying selector {i}/{len(button_selectors)}: {selector[:50]}...")
                            if selector.startswith('//'):
                                # XPath selector
                                button = wait.until(EC.presence_of_element_located((By.XPATH, selector)))
                            else:
                                # CSS selector
                                button = wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, selector)))
                            
                            if button:
                                # Check if button is visible and displayed
                                is_displayed = button.is_displayed()
                                is_enabled = button.is_enabled()
                                button_text = button.text.strip() if button.text else "No text"
                                
                                logger.info(f"Found button with selector {i}!")
                                logger.info(f"  Button text: '{button_text}'")
                                logger.info(f"  Is displayed: {is_displayed}")
                                logger.info(f"  Is enabled: {is_enabled}")
                                
                                # Verify this is the "Show more" button by checking text
                                button_text_lower = button_text.lower()
                                if "show more" not in button_text_lower:
                                    logger.warning(f"Button text '{button_text}' does not contain 'Show more', skipping...")
                                    continue
                                
                                if not is_displayed:
                                    logger.warning("Button found but not displayed, trying next selector...")
                                    continue
                                
                                if not is_enabled:
                                    logger.warning("Button found but not enabled, trying next selector...")
                                    continue
                                
                                logger.info("Button is visible and enabled! Waiting for it to be clickable...")
                                # Wait for button to be clickable
                                button = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR if not selector.startswith('//') else By.XPATH, selector)))
                                button_found = True
                                break
                        except (TimeoutException, NoSuchElementException):
                            logger.debug(f"Selector {i} did not find button, trying next...")
                            continue
                    
                    if button and button_found:
                        # Scroll to button
                        logger.info("Scrolling to 'Show more' button...")
                        self.driver.execute_script("arguments[0].scrollIntoView({behavior: 'smooth', block: 'center'});", button)
                        # Randomize wait after scrolling (between 0.5-1.5 seconds)
                        scroll_wait = random.uniform(0.5, 1.5)
                        time.sleep(scroll_wait)
                        
                        # Try regular click first, fallback to JavaScript click
                        try:
                            logger.info("Clicking 'Show more' button...")
                            button.click()
                        except Exception as click_error:
                            logger.debug(f"Regular click failed, trying JavaScript click: {click_error}")
                            # Use JavaScript click as fallback
                            self.driver.execute_script("arguments[0].click();", button)
                        
                        click_count += 1
                        # Randomize wait after clicking (between 3-5 seconds for content to load)
                        content_wait = random.uniform(3.0, 5.0)
                        logger.info(f"Clicked 'Show more' button (click #{click_count}), waiting {content_wait:.2f}s for content to load...")
                        time.sleep(content_wait)
                    else:
                        logger.info("'Show more' button not found after trying all selectors. All perfumes may already be loaded.")
                        break
                        
                except TimeoutException:
                    logger.info("'Show more' button not found within timeout, all perfumes may be loaded")
                    break
                except Exception as e:
                    error_str = str(e)
                    # Check if it's a connection/timeout error
                    if "timeout" in error_str.lower() or "Read timed out" in error_str or "HTTPConnectionPool" in error_str:
                        logger.warning(f"Timeout error when clicking 'Show more' button: {error_str}")
                        logger.info("This may indicate the page is slow or ChromeDriver is unresponsive.")
                        logger.info("Waiting longer and will try to continue with current perfumes...")
                        time.sleep(self.delay * 3)  # Wait longer on timeout
                        # Try to continue - maybe we can still extract what we have
                        break
                    else:
                        logger.warning(f"Error clicking 'Show more' button: {e}")
                        time.sleep(self.delay)  # Delay even on error
                        break
            
            # Final extraction (in case we missed any)
            logger.info("Performing final extraction of perfume URLs...")
            try:
                final_urls = self._extract_perfume_urls_from_selenium()
                added_count = 0
                for url in final_urls:
                    if url not in seen_urls:
                        seen_urls.add(url)
                        perfume_urls.append(url)
                        added_count += 1
                
                if added_count > 0:
                    logger.info(f"Added {added_count} more URLs in final extraction")
            except Exception as e:
                logger.warning(f"Error in final extraction: {e}")
            
            logger.info(f"Extracted {len(perfume_urls)} total perfume URLs from search page")
            
        except Exception as e:
            logger.error(f"Error using Selenium: {type(e).__name__}: {e}")
            import traceback
            logger.error(f"Full traceback:\n{traceback.format_exc()}")
            # Try to extract URLs even if there was an error
            try:
                logger.info("Attempting to extract URLs despite error...")
                error_urls = self._extract_perfume_urls_from_selenium()
                for url in error_urls:
                    if url not in seen_urls:
                        seen_urls.add(url)
                        perfume_urls.append(url)
                if perfume_urls:
                    logger.info(f"Successfully extracted {len(perfume_urls)} URLs despite error")
            except Exception as extract_error:
                logger.warning(f"Could not extract URLs after error: {extract_error}")
        finally:
            if self.driver:
                self.driver.quit()
                logger.info("Selenium WebDriver closed")
        
        if max_perfumes:
            perfume_urls = perfume_urls[:max_perfumes]
        
        return perfume_urls
    
    def _extract_perfume_urls_from_selenium(self) -> List[str]:
        """Extract perfume URLs from current Selenium page"""
        perfume_urls = []
        seen_urls = set()
        
        try:
            # Try multiple selectors for the grid container (the class might vary)
            grid_selectors = [
                '.grid.grid-cols-3',
                '.grid.grid-cols-12',
                '[class*="grid"][class*="grid-cols"]',
                'div[class*="grid"]',
            ]
            
            grid = None
            for selector in grid_selectors:
                try:
                    grid = self.driver.find_element(By.CSS_SELECTOR, selector)
                    logger.debug(f"Found grid container with selector: {selector}")
                    break
                except NoSuchElementException:
                    continue
            
            if not grid:
                # If no grid found, try to find all perfume links on the page
                logger.debug("Grid container not found, searching entire page for perfume links...")
                links = self.driver.find_elements(By.CSS_SELECTOR, 'a[href*="/perfume/"]')
            else:
                # Find all perfume links in the grid
                links = grid.find_elements(By.CSS_SELECTOR, 'a[href*="/perfume/"]')
            
            logger.debug(f"Found {len(links)} potential perfume links")
            
            for link in links:
                try:
                    href = link.get_attribute('href')
                    if href:
                        # Clean up the URL
                        href = href.split('#')[0].split('?')[0].rstrip('/')
                        if '/perfume/' in href and href.endswith('.html'):
                            if href not in seen_urls:
                                seen_urls.add(href)
                                perfume_urls.append(href)
                except Exception as e:
                    logger.debug(f"Error processing link: {e}")
                    continue
                    
            logger.debug(f"Extracted {len(perfume_urls)} valid perfume URLs")
        except Exception as e:
            logger.warning(f"Error extracting URLs from Selenium page: {e}")
            import traceback
            logger.debug(traceback.format_exc())
        
        return perfume_urls
    
    def extract_perfumes_from_list_page(self, url: str) -> List[str]:
        """
        Extract individual perfume URLs from a list page
        
        Args:
            url: URL of the perfume list page
        
        Returns:
            List of perfume detail page URLs
        """
        soup = self.get_page(url)
        if not soup:
            return []
        
        perfume_urls = []
        seen_urls = set()
        
        # Find all perfume links - Fragrantica uses various structures
        # Look for links with /perfume/ in href
        perfume_links = soup.find_all('a', href=re.compile(r'/perfume/'))
        
        for link in perfume_links:
            href = link.get('href')
            if href:
                # Clean up the URL
                href = href.split('#')[0]  # Remove anchors
                href = href.split('?')[0]  # Remove query params
                
                # Skip if it's not a direct perfume link (e.g., /perfumes/ page)
                if '/perfume/' in href and href != '/perfumes/':
                    full_url = urljoin(self.BASE_URL, href)
                    
                    # Normalize URL (remove trailing slash, etc.)
                    full_url = full_url.rstrip('/')
                    
                    if full_url not in seen_urls:
                        seen_urls.add(full_url)
                        perfume_urls.append(full_url)
        
        logger.info(f"Extracted {len(perfume_urls)} perfume URLs from {url}")
        if perfume_urls:
            logger.info(f"Sample URLs: {perfume_urls[:3]}")
        return perfume_urls
    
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
                'longevity_votes': {},  # e.g., {"intimate": 431, "moderate": 4517, "strong": 9845, "enormous": 2143}
                'sillage_votes': {},  # Same structure
                'projection_votes': {},  # Same structure
                'season_recommendations': {},  # e.g., {"winter": 100, "spring": 28.5, "summer": 13.4, "fall": 78.2}
                'time_recommendations': {},  # e.g., {"day": 37.1, "night": 82.7}
                'price_range': '',
                'rating': '',
                'votes': ''
            }
            
            # Extract name - usually in h1 or in cellar-name class
            name_elem = soup.find('h1') or soup.find(class_=re.compile(r'cellar-name', re.I))
            if name_elem:
                perfume_data['name'] = name_elem.get_text(strip=True)
            
            # Extract brand - look for designer links
            brand_elem = soup.find('a', href=re.compile(r'/designers/'))
            if brand_elem:
                perfume_data['brand'] = brand_elem.get_text(strip=True)
            else:
                # Alternative: look in breadcrumbs or header
                brand_elem = soup.find('a', href=re.compile(r'/brand/'))
                if brand_elem:
                    perfume_data['brand'] = brand_elem.get_text(strip=True)
            
            # Extract year - look for 4-digit year in various places
            year_pattern = re.compile(r'\b(19|20)\d{2}\b')
            # Search in text nodes
            for text_node in soup.find_all(string=True):
                match = year_pattern.search(text_node)
                if match:
                    # Check if it's in a relevant context (not just random numbers)
                    parent = text_node.find_parent()
                    if parent:
                        parent_text = parent.get_text().lower()
                        if any(keyword in parent_text for keyword in ['year', 'release', 'launch', 'introduced']):
                            perfume_data['year'] = match.group()
                            break
            # If not found in context, just get first year match
            if not perfume_data['year']:
                for text_node in soup.find_all(string=True):
                    match = year_pattern.search(text_node)
                    if match:
                        year_val = match.group()
                        # Reasonable year range
                        if 1900 <= int(year_val) <= 2030:
                            perfume_data['year'] = year_val
                            break
            
            # Extract perfumer(s) - can be multiple
            perfumer_elems = soup.find_all('a', href=re.compile(r'/perfumer/'))
            if perfumer_elems:
                perfumers = [p.get_text(strip=True) for p in perfumer_elems]
                perfume_data['perfumer'] = ', '.join(perfumers)
            
            # Extract gender - look for gender indicators
            gender_keywords = ['Men', 'Women', 'Unisex', 'Male', 'Female']
            for keyword in gender_keywords:
                gender_elem = soup.find(string=re.compile(keyword, re.I))
                if gender_elem:
                    perfume_data['gender'] = keyword
                    break
            
            # Extract fragrance family
            family_elems = soup.find_all('a', href=re.compile(r'/families/'))
            if family_elems:
                families = [f.get_text(strip=True) for f in family_elems]
                perfume_data['fragrance_family'] = ', '.join(families)
            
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
                
                # Split by comma and clean
                perfume_data['top_notes'] = [n.strip() for n in top_notes_text.split(',') if n.strip()]
                perfume_data['middle_notes'] = [n.strip() for n in middle_notes_text.split(',') if n.strip()]
                perfume_data['base_notes'] = [n.strip() for n in base_notes_text.split(',') if n.strip()]
            
            # Extract notes from pyramid-level elements (more reliable)
            # Look for pyramid-level elements with notes attribute
            top_notes_pyramid = soup.find('pyramid-level', {'notes': 'top'})
            if top_notes_pyramid:
                top_note_links = top_notes_pyramid.find_all('a', href=re.compile(r'/notes/'))
                if top_note_links:
                    perfume_data['top_notes'] = [link.get_text(strip=True) for link in top_note_links]
            
            middle_notes_pyramid = soup.find('pyramid-level', {'notes': 'middle'})
            if middle_notes_pyramid:
                middle_note_links = middle_notes_pyramid.find_all('a', href=re.compile(r'/notes/'))
                if middle_note_links:
                    perfume_data['middle_notes'] = [link.get_text(strip=True) for link in middle_note_links]
            
            base_notes_pyramid = soup.find('pyramid-level', {'notes': 'base'})
            if base_notes_pyramid:
                base_note_links = base_notes_pyramid.find_all('a', href=re.compile(r'/notes/'))
                if base_note_links:
                    perfume_data['base_notes'] = [link.get_text(strip=True) for link in base_note_links]
            
            # Extract notes - Fragrantica has specific structure for top/middle/base notes
            # Look for note sections (fallback method)
            notes_sections = soup.find_all('div', class_=re.compile(r'cellar', re.I))
            
            # Try to find notes in the typical Fragrantica structure (if pyramid-level didn't work)
            if not perfume_data['top_notes']:
            # Top notes
            top_section = soup.find('div', {'id': re.compile(r'top', re.I)}) or \
                         soup.find('div', class_=re.compile(r'top.*note', re.I))
            if top_section:
                top_notes = top_section.find_all('a', href=re.compile(r'/notes/'))
                perfume_data['top_notes'] = [note.get_text(strip=True) for note in top_notes]
            
            if not perfume_data['middle_notes']:
            # Middle notes
            middle_section = soup.find('div', {'id': re.compile(r'middle|heart', re.I)}) or \
                           soup.find('div', class_=re.compile(r'middle.*note|heart.*note', re.I))
            if middle_section:
                middle_notes = middle_section.find_all('a', href=re.compile(r'/notes/'))
                perfume_data['middle_notes'] = [note.get_text(strip=True) for note in middle_notes]
            
            if not perfume_data['base_notes']:
            # Base notes
            base_section = soup.find('div', {'id': re.compile(r'base', re.I)}) or \
                          soup.find('div', class_=re.compile(r'base.*note', re.I))
            if base_section:
                base_notes = base_section.find_all('a', href=re.compile(r'/notes/'))
                perfume_data['base_notes'] = [note.get_text(strip=True) for note in base_notes]
            
            # If notes sections weren't found, try alternative approach
            if not perfume_data['top_notes'] and not perfume_data['middle_notes'] and not perfume_data['base_notes']:
                all_note_links = soup.find_all('a', href=re.compile(r'/notes/'))
                # Try to categorize by position or context
                for i, note_link in enumerate(all_note_links[:30]):  # Limit to first 30
                    note_text = note_link.get_text(strip=True)
                    parent = note_link.find_parent()
                    if parent:
                        parent_text = parent.get_text().lower()
                        if 'top' in parent_text or i < 10:
                            if note_text not in perfume_data['top_notes']:
                                perfume_data['top_notes'].append(note_text)
                        elif 'middle' in parent_text or 'heart' in parent_text or 10 <= i < 20:
                            if note_text not in perfume_data['middle_notes']:
                                perfume_data['middle_notes'].append(note_text)
                        elif 'base' in parent_text or i >= 20:
                            if note_text not in perfume_data['base_notes']:
                                perfume_data['base_notes'].append(note_text)
            
            # Extract description - usually in a div with description or text content
            desc_elem = soup.find('div', class_=re.compile(r'description|text', re.I)) or \
                       soup.find('div', {'itemprop': 'description'}) or \
                       soup.find('p', class_=re.compile(r'description', re.I))
            if desc_elem:
                perfume_data['description'] = desc_elem.get_text(strip=True)
            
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
            # Look for text patterns that indicate actual values (not survey results)
            main_text_for_metrics = soup.get_text()
            
            # Extract longevity - look for patterns like "12+ hour longevity" or "Exceptional 12+ hour longevity"
            # Avoid survey/voting sections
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
            # Pattern: "2.81 out of 4" or similar
            sillage_patterns = [
                r'(Perfume\s+sillage[:\s]+(\d+\.?\d*)\s*out\s*of\s*(\d+))',
                r'(sillage[:\s]+(\d+\.?\d*)\s*out\s*of\s*(\d+))',
            ]
            for pattern in sillage_patterns:
                sillage_match = re.search(pattern, main_text_for_metrics, re.I)
                if sillage_match:
                    perfume_data['sillage'] = sillage_match.group(0).strip()
                    break
            
            # Extract projection - look for descriptive text
            projection_patterns = [
                r'(Powerful[^.]*projection)',
                r'([^.]*room-filling\s+projection)',
                r'([^.]*projection[^.]*)',
            ]
            for pattern in projection_patterns:
                projection_match = re.search(pattern, main_text_for_metrics, re.I)
                if projection_match:
                    perfume_data['projection'] = projection_match.group(1).strip()
                    break
            
            # Extract voting data for longevity, sillage, and projection
            # Look for vote-button-name and vote-button-legend elements
            # Sillage votes
            sillage_section = soup.find('span', string=re.compile(r'SILLAGE', re.I))
            if sillage_section:
                sillage_container = sillage_section.find_parent()
                if sillage_container:
                    vote_rows = sillage_container.find_all('div', class_='grid-x')
                    for row in vote_rows:
                        name_elem = row.find('span', class_='vote-button-name')
                        legend_elem = row.find('span', class_='vote-button-legend')
                        if name_elem and legend_elem:
                            vote_name = name_elem.get_text(strip=True).lower()
                            vote_count = legend_elem.get_text(strip=True)
                            if vote_count.isdigit():
                                perfume_data['sillage_votes'][vote_name] = int(vote_count)
            
            # Longevity votes (similar structure)
            longevity_section = soup.find('span', string=re.compile(r'LONGEVITY', re.I))
            if longevity_section:
                longevity_container = longevity_section.find_parent()
                if longevity_container:
                    vote_rows = longevity_container.find_all('div', class_='grid-x')
                    for row in vote_rows:
                        name_elem = row.find('span', class_='vote-button-name')
                        legend_elem = row.find('span', class_='vote-button-legend')
                        if name_elem and legend_elem:
                            vote_name = name_elem.get_text(strip=True).lower()
                            vote_count = legend_elem.get_text(strip=True)
                            if vote_count.isdigit():
                                perfume_data['longevity_votes'][vote_name] = int(vote_count)
            
            # Projection votes (similar structure)
            projection_section = soup.find('span', string=re.compile(r'PROJECTION', re.I))
            if projection_section:
                projection_container = projection_section.find_parent()
                if projection_container:
                    vote_rows = projection_container.find_all('div', class_='grid-x')
                    for row in vote_rows:
                        name_elem = row.find('span', class_='vote-button-name')
                        legend_elem = row.find('span', class_='vote-button-legend')
                        if name_elem and legend_elem:
                            vote_name = name_elem.get_text(strip=True).lower()
                            vote_count = legend_elem.get_text(strip=True)
                            if vote_count.isdigit():
                                perfume_data['projection_votes'][vote_name] = int(vote_count)
            
            # Extract season recommendations (winter, spring, summer, fall)
            # Look for elements with index attributes and vote-button-legend with season names
            season_elements = soup.find_all('div', {'index': True})
            for elem in season_elements:
                legend_elem = elem.find('span', class_='vote-button-legend')
                if legend_elem:
                    season_name = legend_elem.get_text(strip=True).lower()
                    if season_name in ['winter', 'spring', 'summer', 'fall', 'autumn']:
                        # Extract percentage from the progress bar width
                        progress_bar = elem.find('div', style=re.compile(r'width:\s*(\d+\.?\d*)%'))
                        if progress_bar:
                            width_match = re.search(r'width:\s*(\d+\.?\d*)%', progress_bar.get('style', ''))
                            if width_match:
                                percentage = float(width_match.group(1))
                                perfume_data['season_recommendations'][season_name] = percentage
            
            # Extract time recommendations (day, night)
            # Similar structure to seasons
            for elem in season_elements:
                legend_elem = elem.find('span', class_='vote-button-legend')
                if legend_elem:
                    time_name = legend_elem.get_text(strip=True).lower()
                    if time_name in ['day', 'night']:
                        progress_bar = elem.find('div', style=re.compile(r'width:\s*(\d+\.?\d*)%'))
                        if progress_bar:
                            width_match = re.search(r'width:\s*(\d+\.?\d*)%', progress_bar.get('style', ''))
                            if width_match:
                                percentage = float(width_match.group(1))
                                perfume_data['time_recommendations'][time_name] = percentage
            
            logger.info(f"Scraped: {perfume_data['name']} by {perfume_data['brand']}")
            return perfume_data
            
        except Exception as e:
            logger.error(f"Error scraping {url}: {e}")
            import traceback
            logger.debug(traceback.format_exc())
            return None
    
    def scrape_all(self, max_pages: Optional[int] = None, max_perfumes: Optional[int] = None):
        """
        Scrape all perfumes from Fragrantica
        
        Args:
            max_pages: Maximum number of list pages to process
            max_perfumes: Maximum number of perfumes to scrape
        """
        logger.info("Starting Fragrantica scraper...")
        
        # Extract perfume URLs from search page using Selenium to click "Show more"
        all_perfume_urls = []
        seen_urls = set()
        
        logger.info("Extracting perfume URLs from search page...")
        
        if self.use_selenium:
            logger.info("Using Selenium to load all perfumes from search page...")
            all_perfume_urls = self.extract_perfumes_with_selenium(max_perfumes=max_perfumes)
        else:
            # Fallback to regular HTTP requests if Selenium not available
            logger.info("Selenium not available, using regular HTTP requests...")
            soup = self.get_page(self.SEARCH_URL)
            if soup:
                perfume_urls = self.extract_perfumes_from_search_page(soup)
                for url in perfume_urls:
                    if url not in seen_urls:
                        seen_urls.add(url)
                        all_perfume_urls.append(url)
            if max_perfumes and len(all_perfume_urls) >= max_perfumes:
                all_perfume_urls = all_perfume_urls[:max_perfumes]
                break
        
        # Remove duplicates while preserving order
        seen = set()
        unique_urls = []
        for url in all_perfume_urls:
            if url not in seen:
                seen.add(url)
                unique_urls.append(url)
        all_perfume_urls = unique_urls
        
        logger.info(f"Found {len(all_perfume_urls)} unique perfumes to scrape")
        if all_perfume_urls:
            logger.info(f"Sample perfume URLs: {all_perfume_urls[:3]}")
        
        # Scrape each perfume
        if not all_perfume_urls:
            logger.warning("No perfume URLs found to scrape!")
            return
        
        for i, perfume_url in enumerate(all_perfume_urls, 1):
            # Skip if we've already scraped this URL
            if perfume_url in self.scraped_urls:
                logger.info(f"Skipping duplicate URL: {perfume_url}")
                continue
            
            logger.info(f"Scraping perfume {i}/{len(all_perfume_urls)}: {perfume_url}")
            perfume_data = self.scrape_perfume_details(perfume_url)
            if perfume_data:
                # Mark URL as scraped before appending
                self.scraped_urls.add(perfume_url)
                self.perfumes.append(perfume_data)
                logger.info(f"Successfully scraped: {perfume_data.get('name', 'Unknown')}")
                
                # Save incrementally after each perfume (so progress isn't lost on interruption)
                try:
                    self.save_to_json(silent=True)
                    self.save_to_csv(silent=True)
                except Exception as e:
                    logger.warning(f"Failed to save incrementally: {e}")
            else:
                logger.warning(f"Failed to scrape data from: {perfume_url}")
        
        logger.info(f"Scraping complete! Collected {len(self.perfumes)} perfumes out of {len(all_perfume_urls)} attempted")
    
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
        """Save scraped data to JSON file
        
        Args:
            filename: Output filename
            silent: If True, don't print messages (useful for incremental saves)
        """
        if not self.perfumes:
            return
        
        try:
            import os
            # Use absolute path to ensure file is saved in the right location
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
                logger.debug(f"Removed {len(self.perfumes) - len(unique_perfumes)} duplicate perfumes before saving")
                self.perfumes = unique_perfumes
            
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(self.perfumes, f, indent=2, ensure_ascii=False)
            if not silent:
                logger.info(f"Saved {len(self.perfumes)} perfumes to {filepath}")
                print(f"[OK] JSON file saved: {filepath}")
            else:
                logger.debug(f"Incrementally saved {len(self.perfumes)} perfumes to {filepath}")
        except Exception as e:
            logger.error(f"Error saving JSON file: {e}")
            if not silent:
                print(f"[ERROR] Error saving JSON file: {e}")
            raise
    
    def save_to_csv(self, filename: str = 'fragrantica_perfumes.csv', silent: bool = False):
        """Save scraped data to CSV file
        
        Args:
            filename: Output filename
            silent: If True, don't print messages (useful for incremental saves)
        """
        # Always create the file, even if empty (with headers)
        try:
            import os
            filepath = os.path.abspath(filename)
        fieldnames = [
            'name', 'brand', 'year', 'perfumer', 'gender', 'fragrance_family',
            'top_notes', 'middle_notes', 'base_notes', 'description',
                'longevity', 'sillage', 'projection',
                'longevity_votes', 'sillage_votes', 'projection_votes',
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


def main():
    """Main function to run the scraper"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Scrape perfumes from Fragrantica')
    parser.add_argument('--max-pages', type=int, default=None, 
                       help='Maximum number of list pages to scrape (None for all)')
    parser.add_argument('--max-perfumes', type=int, default=None,
                       help='Maximum number of perfumes to scrape (None for all)')
    parser.add_argument('--delay', type=float, default=3.0,
                       help='Delay between requests in seconds (default: 3.0, increased to avoid rate limiting)')
    parser.add_argument('--test', action='store_true',
                       help='Run in test mode (scrapes 5 pages, 50 perfumes)')
    parser.add_argument('--max-show-more-clicks', type=int, default=None,
                       help='Maximum number of times to click "Show more" button (None = unlimited)')
    parser.add_argument('--no-selenium', action='store_true',
                       help='Disable Selenium and use regular HTTP requests (may miss some perfumes)')
    
    args = parser.parse_args()
    
    # Test mode defaults
    if args.test:
        max_pages = 5
        max_perfumes = 50
        delay = 3.0  # Increased to avoid rate limiting
        max_show_more_clicks = 10  # Limit clicks in test mode
    else:
        max_pages = args.max_pages
        max_perfumes = args.max_perfumes
        delay = args.delay
        max_show_more_clicks = args.max_show_more_clicks
    
    # Warn if delay is too low
    if delay < 2.0:
        logger.warning(f"Delay ({delay}s) is quite low. Consider using at least 3.0s to avoid rate limiting (429 errors).")
    
    use_selenium = not args.no_selenium
    scraper = FragranticaScraper(delay=delay, use_selenium=use_selenium, max_show_more_clicks=max_show_more_clicks)
    
    # Load existing data to avoid duplicates on restart
    scraper.load_existing_data()
    
    try:
    # Scrape perfumes
    scraper.scrape_all(max_pages=max_pages, max_perfumes=max_perfumes)
    
        # Final save (files are already saved incrementally, but this confirms completion)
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
            import os
            print("Data saved to:")
            print(f"  - {os.path.abspath('fragrantica_perfumes.json')}")
            print(f"  - {os.path.abspath('fragrantica_perfumes.csv')}")
        else:
            print("No perfumes were collected before interruption.")
    except Exception as e:
        logger.error(f"Error during scraping: {e}")
        print(f"\n[ERROR] Error: {e}")
        if scraper.perfumes:
            print(f"Progress saved! Collected {len(scraper.perfumes)} perfumes before error.")
            print("(Files are saved incrementally, so all progress is preserved)")
            import os
    print("Data saved to:")
            print(f"  - {os.path.abspath('fragrantica_perfumes.json')}")
            print(f"  - {os.path.abspath('fragrantica_perfumes.csv')}")
        raise


if __name__ == "__main__":
    main()

