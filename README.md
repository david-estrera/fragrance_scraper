# Fragrantica Perfume Scraper

A Python web scraper to extract perfume data from Fragrantica.com.

## Features

- **Two-stage scraping process:**
  1. **URL Scraper** - Collects perfume URLs by scraping brand pages (no 1012 limit!)
  2. **Detail Scraper** - Extracts detailed information from each perfume page

- Scrapes perfume details including:
  - Name and brand
  - Year of release
  - Perfumer information
  - Gender classification
  - Fragrance family
  - Top, middle, and base notes
  - Description
  - **Longevity votes** (very weak, weak, moderate, long lasting, eternal)
  - **Sillage votes** (intimate, moderate, strong, enormous)
  - **Gender votes** (female, more female, unisex, more male, male)
  - **Season recommendations** (winter, spring, summer, fall percentages)
  - **Time recommendations** (day, night percentages)

- Saves data to both JSON and CSV formats
- Incremental saving (progress is preserved if interrupted)
- Bypasses Cloudflare protection using cloudscraper and undetected-chromedriver
- Comprehensive error handling and logging

## Installation

1. Install Python dependencies:
```bash
pip install -r requirements.txt
```

## Usage

### Step 1: Collect Perfume URLs

Run the URL scraper to collect perfume URLs by visiting brand pages:

```bash
python fragrantica_url_scraper.py --max-perfumes 5000
```

This will:
- Fetch the list of all brands from Fragrantica
- Visit each brand page and extract perfume URLs
- Stop when target number is reached
- Save URLs to `perfume_urls.txt` incrementally

#### URL Scraper Options

| Option | Description | Default |
|--------|-------------|---------|
| `--max-perfumes N` | Target number of perfumes to collect | No limit |
| `--max-brands N` | Maximum brands to scrape | All brands |
| `--popular-only` | Only scrape popular brands (faster) | False |
| `--delay SECONDS` | Delay between requests | 1.5 |
| `--output FILE` | Output file for URLs | perfume_urls.txt |

Examples:
```bash
# Collect 5000 perfumes
python fragrantica_url_scraper.py --max-perfumes 5000

# Collect from popular brands only (faster)
python fragrantica_url_scraper.py --popular-only --max-perfumes 1000

# Collect ALL perfumes from ALL brands (may take a while)
python fragrantica_url_scraper.py

# Scrape only first 10 brands
python fragrantica_url_scraper.py --max-brands 10
```

### Step 2: Scrape Perfume Details

After collecting URLs, run the detail scraper to extract information from each perfume page:

```bash
python fragrantica_detail_scraper.py --use-selenium
```

**Important:** The `--use-selenium` flag is required to capture vote data and recommendations (loaded via JavaScript).

#### Detail Scraper Options

| Option | Description | Default |
|--------|-------------|---------|
| `--urls-file FILE` | File containing perfume URLs | perfume_urls.txt |
| `--max-perfumes N` | Maximum perfumes to scrape | All |
| `--delay SECONDS` | Delay between requests | 3.0 |
| `--use-selenium` | Use Selenium for JavaScript content | Required for votes |

Examples:
```bash
# Scrape first 10 perfumes
python fragrantica_detail_scraper.py --use-selenium --max-perfumes 10

# Use custom URLs file
python fragrantica_detail_scraper.py --urls-file my_urls.txt --use-selenium

# Longer delay between requests
python fragrantica_detail_scraper.py --use-selenium --delay 5.0
```

## Output Files

### URL Scraper Output
- `perfume_urls.txt` - One URL per line

### Detail Scraper Output
- `fragrantica_perfumes.json` - JSON format with full data structure
- `fragrantica_perfumes.csv` - CSV format for spreadsheet analysis

### Sample JSON Output
```json
{
  "url": "https://www.fragrantica.com/perfume/Lattafa-Perfumes/Khamrah-75805.html",
  "name": "Khamrah",
  "brand": "Lattafa Perfumes",
  "image": "https://fimgs.net/mdimg/perfume-thumbs/375x500.75805.jpg",
  "year": "2022",
  "fragrance_family": "Oriental Spicy",
  "top_notes": ["Cinnamon", "Nutmeg", "Bergamot"],
  "middle_notes": ["Dates", "Praline", "Tuberose", "Mahonial"],
  "base_notes": ["Vanilla", "Tonka Bean", "Amberwood", "Myrrh", "Benzoin", "Akigalawood"],
  "longevity_votes": {"very weak": 198, "weak": 423, "moderate": 4564, "long lasting": 10929, "eternal": 3568},
  "sillage_votes": {"intimate": 597, "moderate": 6273, "strong": 9983, "enormous": 2202},
  "gender_votes": {"female": 1400, "more female": 2604, "unisex": 11985, "more male": 3127, "male": 1233},
  "season_recommendations": {"winter": 100.0, "spring": 20.9, "summer": 12.0, "fall": 82.3},
  "time_recommendations": {"day": 36.5, "night": 79.3}
}
```

## Important Notes

- **No 1012 Limit**: The URL scraper visits brand pages directly, bypassing the search page's 1012 limit.
- **Selenium Required for Details**: The detail scraper uses `undetected-chromedriver` to capture JavaScript-rendered vote data.
- **Rate Limiting**: The scraper includes delays between requests to be respectful to Fragrantica's servers.
- **Incremental Saving**: Progress is saved after each operation, so you can safely interrupt with Ctrl+C and resume later.
- **Terms of Service**: Make sure you comply with Fragrantica's Terms of Service when scraping.

## Disclaimer

This scraper is for educational purposes. Always respect website terms of service and robots.txt files. Consider reaching out to Fragrantica for official API access if available.
