"""
Fragrantica URL Scraper
Scrapes perfume URLs from Fragrantica by brand pages (no 1012 limit!)
"""

import cloudscraper
from bs4 import BeautifulSoup
import time
import re
import random
from urllib.parse import urljoin
from typing import List, Optional, Set
import logging
import os

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class FragranticaURLScraper:
    """
    Scraper for finding perfume URLs from Fragrantica brand pages
    """
    
    BASE_URL = "https://www.fragrantica.com"
    DESIGNERS_URL = "https://www.fragrantica.com/designers/"
    
    def __init__(self, delay: float = 3.0):
        """
        Initialize the URL scraper
        
        Args:
            delay: Delay between requests in seconds (to be respectful)
        """
        self.delay = delay
        self.rate_limit_cooldown = 0  # Extra cooldown after rate limiting
        # Use cloudscraper to bypass Cloudflare protection
        self.session = cloudscraper.create_scraper(
            browser={
                'browser': 'chrome',
                'platform': 'windows',
                'desktop': True
            }
        )
    
    def _get_page(self, url: str, max_retries: int = 5) -> Optional[BeautifulSoup]:
        """Get a page with retry logic"""
        for attempt in range(max_retries):
            try:
                # Apply cooldown if we were recently rate limited
                if self.rate_limit_cooldown > 0:
                    logger.info(f"Cooldown: waiting {self.rate_limit_cooldown:.0f}s...")
                    time.sleep(self.rate_limit_cooldown)
                    self.rate_limit_cooldown = max(0, self.rate_limit_cooldown - 30)
                
                response = self.session.get(url, timeout=30)
                if response.status_code == 200:
                    return BeautifulSoup(response.text, 'html.parser')
                elif response.status_code == 429:
                    # Exponential backoff: 30s, 60s, 120s, 240s, 480s
                    wait_time = 30 * (2 ** attempt)
                    logger.warning(f"Rate limited (429), waiting {wait_time}s... (attempt {attempt + 1}/{max_retries})")
                    time.sleep(wait_time)
                    # Set cooldown for next requests
                    self.rate_limit_cooldown = 60
                else:
                    logger.warning(f"Got status {response.status_code} for {url}")
            except Exception as e:
                logger.warning(f"Error fetching {url}: {e}")
                time.sleep(self.delay * (attempt + 1))
        return None
    
    def get_popular_brands(self, limit: Optional[int] = None) -> List[dict]:
        """
        Get list of popular brands from the designers page
        
        Args:
            limit: Maximum number of brands to return (None = all)
            
        Returns:
            List of dicts with 'name' and 'url' keys
        """
        logger.info("Fetching brand list from designers page...")
        soup = self._get_page(self.DESIGNERS_URL)
        if not soup:
            logger.error("Failed to fetch designers page")
            return []
        
        brands = []
        
        # Find "Most Popular Brands" section
        popular_section = soup.find('span', string=re.compile('Most Popular Brands', re.I))
        if popular_section:
            # Find the grid container after this section
            container = popular_section.find_parent('div', class_='flex')
            if container:
                parent = container.find_parent('div')
                if parent:
                    grid = parent.find_next_sibling('div', class_='grid')
                    if grid:
                        links = grid.find_all('a', href=re.compile(r'/designers/.*\.html'))
                        for link in links:
                            href = link.get('href', '')
                            name = link.get_text(strip=True)
                            if href and name:
                                full_url = urljoin(self.BASE_URL, href)
                                brands.append({'name': name, 'url': full_url})
        
        # Also get brands from the main designer list (alphabetical)
        designer_links = soup.find_all('a', href=re.compile(r'^/designers/[^/]+\.html$'))
        seen_urls = {b['url'] for b in brands}
        for link in designer_links:
            href = link.get('href', '')
            name = link.get_text(strip=True)
            if href and name and len(name) > 1:
                full_url = urljoin(self.BASE_URL, href)
                if full_url not in seen_urls:
                    seen_urls.add(full_url)
                    brands.append({'name': name, 'url': full_url})
        
        logger.info(f"Found {len(brands)} brands")
        
        if limit:
            brands = brands[:limit]
            logger.info(f"Limited to {len(brands)} brands")
        
        return brands
    
    def get_all_brands(self) -> List[dict]:
        """
        Get ALL brands (A-Z) from the designers page
        
        Returns:
            List of dicts with 'name' and 'url' keys
        """
        logger.info("Fetching ALL brands from designers page...")
        soup = self._get_page(self.DESIGNERS_URL)
        if not soup:
            logger.error("Failed to fetch designers page")
            return []
        
        brands = []
        seen_urls = set()
        
        # Find all designer links
        designer_links = soup.find_all('a', href=re.compile(r'^/designers/[^/]+\.html$'))
        for link in designer_links:
            href = link.get('href', '')
            name = link.get_text(strip=True)
            if href and name and len(name) > 1:
                full_url = urljoin(self.BASE_URL, href)
                if full_url not in seen_urls:
                    seen_urls.add(full_url)
                    brands.append({'name': name, 'url': full_url})
        
        logger.info(f"Found {len(brands)} total brands")
        return brands
    
    def get_perfumes_from_brand(self, brand_url: str) -> List[str]:
        """
        Get all perfume URLs from a brand page
        
        Args:
            brand_url: URL of the brand page
            
        Returns:
            List of perfume URLs
        """
        soup = self._get_page(brand_url)
        if not soup:
            return []
        
        perfume_urls = []
        seen = set()
        
        # Find all perfume links
        perfume_links = soup.find_all('a', href=re.compile(r'/perfume/[^/]+/[^/]+\.html'))
        for link in perfume_links:
            href = link.get('href', '')
            if href:
                # Clean up the URL
                href = href.split('#')[0].split('?')[0].rstrip('/')
                full_url = urljoin(self.BASE_URL, href)
                if full_url not in seen:
                    seen.add(full_url)
                    perfume_urls.append(full_url)
        
        return perfume_urls
    
    def scrape_by_brands(self, max_perfumes: Optional[int] = None, 
                         max_brands: Optional[int] = None,
                         popular_only: bool = False,
                         output_file: str = 'perfume_urls.txt') -> List[str]:
        """
        Scrape perfume URLs by visiting brand pages
        
        Args:
            max_perfumes: Stop after collecting this many perfumes (None = no limit)
            max_brands: Maximum brands to scrape (None = all)
            popular_only: Only scrape popular brands (default: False, scrapes all A-Z brands)
            output_file: File to save URLs incrementally
            
        Returns:
            List of all perfume URLs
        """
        # Get brands
        if popular_only:
            brands = self.get_popular_brands(limit=max_brands)
        else:
            brands = self.get_all_brands()
            if max_brands:
                brands = brands[:max_brands]
        
        if not brands:
            logger.error("No brands found!")
            return []
        
        all_urls = []
        seen_urls: Set[str] = set()
        
        # Load existing URLs if file exists
        filepath = os.path.abspath(output_file)
        if os.path.exists(filepath):
            with open(filepath, 'r', encoding='utf-8') as f:
                for line in f:
                    url = line.strip()
                    if url:
                        seen_urls.add(url)
                        all_urls.append(url)
            logger.info(f"Loaded {len(all_urls)} existing URLs from {output_file}")
        
        logger.info(f"Scraping {len(brands)} brands...")
        
        for i, brand in enumerate(brands, 1):
            # Check if we have enough
            if max_perfumes and len(all_urls) >= max_perfumes:
                logger.info(f"Reached target of {max_perfumes} perfumes")
                break
            
            brand_name = brand['name']
            brand_url = brand['url']
            
            logger.info(f"[{i}/{len(brands)}] Scraping {brand_name}...")
            
            # Get perfumes from this brand
            perfume_urls = self.get_perfumes_from_brand(brand_url)
            
            # Add new URLs
            new_count = 0
            for url in perfume_urls:
                if url not in seen_urls:
                    seen_urls.add(url)
                    all_urls.append(url)
                    new_count += 1
                    
                    # Check limit after each URL
                    if max_perfumes and len(all_urls) >= max_perfumes:
                        break
            
            logger.info(f"  Found {len(perfume_urls)} perfumes, {new_count} new (total: {len(all_urls)})")
            
            # Save incrementally
            with open(filepath, 'w', encoding='utf-8') as f:
                for url in all_urls:
                    f.write(url + '\n')
            
            # Respectful delay with randomization (looks more human)
            wait_time = self.delay + random.uniform(1, 3)
            time.sleep(wait_time)
        
        logger.info(f"Scraped {len(all_urls)} total perfume URLs")
        return all_urls


def main():
    """Main function to run the URL scraper"""
    import argparse
    
    parser = argparse.ArgumentParser(
        description='Scrape perfume URLs from Fragrantica by brand pages',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Scrape 5000 perfumes from all brands
  python fragrantica_url_scraper.py --max-perfumes 5000
  
  # Scrape only from popular brands
  python fragrantica_url_scraper.py --popular-only --max-perfumes 1000
  
  # Scrape all perfumes from all brands (no limit)
  python fragrantica_url_scraper.py
  
  # Scrape first 10 brands only
  python fragrantica_url_scraper.py --max-brands 10
""")
    parser.add_argument('--max-perfumes', type=int, default=None,
                       help='Target number of perfumes to scrape (default: no limit)')
    parser.add_argument('--max-brands', type=int, default=None,
                       help='Maximum number of brands to scrape (default: all)')
    parser.add_argument('--popular-only', action='store_true',
                       help='Only scrape from popular brands (faster, fewer perfumes)')
    parser.add_argument('--delay', type=float, default=3.0,
                       help='Delay between requests in seconds (default: 3.0)')
    parser.add_argument('--output', type=str, default='perfume_urls.txt',
                       help='Output file to save URLs (default: perfume_urls.txt)')
    
    args = parser.parse_args()
    
    scraper = FragranticaURLScraper(delay=args.delay)
    
    try:
        logger.info("Starting URL extraction by brands...")
        
        urls = scraper.scrape_by_brands(
            max_perfumes=args.max_perfumes,
            max_brands=args.max_brands,
            popular_only=args.popular_only,
            output_file=args.output
        )
        
        filepath = os.path.abspath(args.output)
        logger.info(f"Extracted {len(urls)} perfume URLs")
        logger.info(f"URLs saved to: {filepath}")
        print(f"\n[SUCCESS] Extracted {len(urls)} perfume URLs")
        print(f"URLs saved to: {filepath}")
        
    except KeyboardInterrupt:
        print("\n\n[WARNING] URL extraction interrupted by user (Ctrl+C)")
        print("Progress has been saved - you can resume by running the command again")
    except Exception as e:
        logger.error(f"Error during URL extraction: {e}")
        print(f"\n[ERROR] Error: {e}")
        raise


if __name__ == "__main__":
    main()
