#!/usr/bin/env python3
"""
PPA Finding Engine - Test Script v2
Fixed SEC EDGAR headers and improved parsing.
"""

import json
import re
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, quote

import httpx
from bs4 import BeautifulSoup

# Create output directories
Path("data/raw").mkdir(parents=True, exist_ok=True)
Path("data/metadata").mkdir(parents=True, exist_ok=True)
Path("data/reports").mkdir(parents=True, exist_ok=True)

# Storage for all found PPAs
ALL_PPAS = []


def get_sec_client():
    """Get HTTP client with SEC-compliant headers."""
    # SEC requires a specific user-agent format with email
    return httpx.Client(
        timeout=30.0,
        follow_redirects=True,
        headers={
            "User-Agent": "PPA-Research academic-research@university.edu",
            "Accept-Encoding": "gzip, deflate",
            "Host": "www.sec.gov",
        }
    )


def extract_ppa_metadata(text: str, title: str = "") -> dict:
    """Extract structured metadata from PPA text."""
    metadata = {
        "capacity_mw": None,
        "contract_value_usd": None,
        "term_years": None,
        "parties": [],
        "plant_name": None,
        "fuel_type": None,
        "state": None,
        "effective_date": None,
        "tariff_cents_kwh": None,
    }

    text_lower = text.lower()
    combined = f"{title} {text}".lower()

    # Extract capacity (MW)
    capacity_patterns = [
        r'(\d{1,5}(?:,\d{3})*(?:\.\d+)?)\s*(?:MW|megawatts?)',
        r'capacity\s+(?:of\s+)?(\d{1,5}(?:,\d{3})*(?:\.\d+)?)\s*(?:MW)?',
        r'(\d{1,5}(?:,\d{3})*)\s*megawatt',
    ]
    for pattern in capacity_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            capacity = match.group(1).replace(',', '')
            try:
                metadata["capacity_mw"] = float(capacity)
            except:
                pass
            break

    # Extract term/duration
    term_patterns = [
        r'(?:initial\s+)?term\s+(?:of\s+)?(\d+)\s*(?:\(\w+\)\s*)?years?',
        r'(\d+)[\s-]*year\s+(?:initial\s+)?term',
        r'period\s+of\s+(\d+)\s*years?',
        r'(\d+)\s+years?\s+(?:from|after|following)',
    ]
    for pattern in term_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            try:
                metadata["term_years"] = int(match.group(1))
            except:
                pass
            break

    # Extract price/tariff (cents per kWh)
    price_patterns = [
        r'(\d+(?:\.\d+)?)\s*(?:cents?|¢)\s*(?:per\s+)?(?:kWh|kilowatt[\s-]?hour)',
        r'\$\s*(\d+(?:\.\d+)?)\s*(?:per\s+)?(?:MWh|megawatt[\s-]?hour)',
    ]
    for pattern in price_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            try:
                price = float(match.group(1))
                if "MWh" in pattern:
                    price = price / 10  # Convert $/MWh to cents/kWh
                metadata["tariff_cents_kwh"] = price
            except:
                pass
            break

    # Extract dollar amounts (contract value)
    value_patterns = [
        r'\$\s*(\d{1,3}(?:,\d{3})*(?:\.\d+)?)\s*(?:million|MM)',
        r'\$\s*(\d{1,3}(?:,\d{3})*(?:\.\d+)?)\s*billion',
        r'(\d{1,3}(?:,\d{3})*(?:\.\d+)?)\s*(?:million|MM)\s*(?:dollars?|\$)',
    ]
    for pattern in value_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            try:
                value = float(match.group(1).replace(',', ''))
                if 'billion' in pattern.lower():
                    value *= 1000
                metadata["contract_value_usd"] = value * 1_000_000
            except:
                pass
            break

    # Detect fuel type
    if any(kw in combined for kw in ["coal", "coal-fired", "thermal coal", "bituminous", "lignite"]):
        metadata["fuel_type"] = "coal"
    elif any(kw in combined for kw in ["natural gas", "gas-fired", "combined cycle", "ccgt", "combustion turbine"]):
        metadata["fuel_type"] = "natural_gas"
    elif any(kw in combined for kw in ["nuclear"]):
        metadata["fuel_type"] = "nuclear"
    elif any(kw in combined for kw in ["hydro", "hydroelectric"]):
        metadata["fuel_type"] = "hydro"

    # Extract parties (company names)
    party_patterns = [
        r'between\s+([A-Z][A-Za-z\s,\.]+(?:Inc|Corp|LLC|Company|Co\.|Ltd))',
        r'(?:Seller|Buyer|Purchaser|Provider)[\s:]+([A-Z][A-Za-z\s]+(?:Inc|Corp|LLC|Company))',
    ]
    for pattern in party_patterns:
        matches = re.findall(pattern, text)
        if matches:
            metadata["parties"].extend([m.strip() for m in matches[:4]])
            break

    # Extract US state
    us_states = {
        "Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR",
        "California": "CA", "Colorado": "CO", "Connecticut": "CT", "Delaware": "DE",
        "Florida": "FL", "Georgia": "GA", "Hawaii": "HI", "Idaho": "ID",
        "Illinois": "IL", "Indiana": "IN", "Iowa": "IA", "Kansas": "KS",
        "Kentucky": "KY", "Louisiana": "LA", "Maine": "ME", "Maryland": "MD",
        "Massachusetts": "MA", "Michigan": "MI", "Minnesota": "MN", "Mississippi": "MS",
        "Missouri": "MO", "Montana": "MT", "Nebraska": "NE", "Nevada": "NV",
        "New Hampshire": "NH", "New Jersey": "NJ", "New Mexico": "NM", "New York": "NY",
        "North Carolina": "NC", "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK",
        "Oregon": "OR", "Pennsylvania": "PA", "Rhode Island": "RI", "South Carolina": "SC",
        "South Dakota": "SD", "Tennessee": "TN", "Texas": "TX", "Utah": "UT",
        "Vermont": "VT", "Virginia": "VA", "Washington": "WA", "West Virginia": "WV",
        "Wisconsin": "WI", "Wyoming": "WY"
    }
    for state_name, abbrev in us_states.items():
        if state_name in text or f" {abbrev} " in text or f", {abbrev}" in text:
            metadata["state"] = state_name
            break

    return metadata


def search_sec_edgar_html():
    """Search SEC EDGAR using the HTML interface."""
    print("\n" + "="*60)
    print("SEC EDGAR - HTML FULL-TEXT SEARCH")
    print("="*60)

    client = httpx.Client(
        timeout=30.0,
        follow_redirects=True,
        headers={
            "User-Agent": "PPA-Research academic-research@university.edu",
            "Accept": "text/html,application/xhtml+xml,application/xml",
        }
    )

    results = []

    # Use the SEC full-text search page
    queries = [
        "power purchase agreement",
        "PPA coal",
        "generation agreement thermal",
        "wholesale power contract coal",
    ]

    for query in queries:
        print(f"\nSearching: {query}")

        # SEC full-text search URL
        search_url = f"https://www.sec.gov/cgi-bin/srch-ia?text={quote(query)}&first=1&last=40"

        try:
            response = client.get(search_url)
            print(f"  Status: {response.status_code}")

            if response.status_code == 200:
                soup = BeautifulSoup(response.text, "lxml")

                # Parse search results
                for row in soup.select("table tr"):
                    cells = row.find_all("td")
                    if len(cells) >= 2:
                        link = cells[0].find("a")
                        if link:
                            title = link.get_text(strip=True)
                            url = link.get("href", "")

                            if not url.startswith("http"):
                                url = f"https://www.sec.gov{url}"

                            result = {
                                "source": "SEC EDGAR",
                                "title": title,
                                "url": url,
                                "query": query,
                            }
                            results.append(result)
                            print(f"    Found: {title[:60]}...")

        except Exception as e:
            print(f"  Error: {e}")

        time.sleep(2)  # Rate limit

    print(f"\nTotal SEC HTML results: {len(results)}")
    client.close()
    return results


def search_sec_company_filings():
    """Search SEC company filings directly via data.sec.gov."""
    print("\n" + "="*60)
    print("SEC EDGAR - COMPANY FILINGS SEARCH")
    print("="*60)

    # SEC data API allows this format
    client = httpx.Client(
        timeout=30.0,
        follow_redirects=True,
        headers={
            "User-Agent": "PPA-Research academic-research@university.edu",
            "Accept": "application/json",
        }
    )

    # Major utility companies
    companies = [
        ("Duke Energy Corporation", "0001326160"),
        ("Southern Company", "0000092122"),
        ("American Electric Power Company Inc", "0000004904"),
        ("Dominion Energy Inc", "0000715957"),
        ("Entergy Corporation", "0000065984"),
        ("FirstEnergy Corp", "0001031296"),
        ("Xcel Energy Inc", "0000072903"),
        ("Vistra Corp", "0001692819"),
        ("PPL Corporation", "0000922224"),
        ("Evergy Inc", "0001711269"),
    ]

    all_exhibits = []

    for company_name, cik in companies:
        print(f"\nSearching: {company_name}")

        try:
            # Get company submissions
            submissions_url = f"https://data.sec.gov/submissions/CIK{cik}.json"
            response = client.get(submissions_url)

            if response.status_code == 200:
                data = response.json()

                # Get company info
                company_info = {
                    "name": data.get("name", company_name),
                    "sic": data.get("sic", ""),
                    "sicDescription": data.get("sicDescription", ""),
                }

                # Get recent filings
                filings = data.get("filings", {}).get("recent", {})
                forms = filings.get("form", [])
                accessions = filings.get("accessionNumber", [])
                dates = filings.get("filingDate", [])
                primary_docs = filings.get("primaryDocument", [])

                # Find 10-K and 8-K filings (most likely to have PPA exhibits)
                for i, form in enumerate(forms[:100]):
                    if form in ["10-K", "10-K/A", "8-K", "8-K/A"]:
                        accession = accessions[i]
                        accession_clean = accession.replace("-", "")

                        print(f"    Checking {form} filed {dates[i]}...")

                        # Get filing index
                        index_url = f"https://www.sec.gov/Archives/edgar/data/{cik.lstrip('0')}/{accession_clean}/{accession}-index.htm"

                        try:
                            idx_response = client.get(index_url)
                            if idx_response.status_code == 200:
                                soup = BeautifulSoup(idx_response.text, "lxml")

                                # Find all document links
                                for row in soup.select("table tr"):
                                    cells = row.find_all("td")
                                    if len(cells) >= 4:
                                        # Get document info
                                        doc_link = cells[2].find("a") if len(cells) > 2 else None
                                        description = cells[1].get_text(strip=True) if len(cells) > 1 else ""
                                        doc_type = cells[3].get_text(strip=True) if len(cells) > 3 else ""

                                        desc_lower = description.lower()

                                        # Check if it's a PPA-related exhibit
                                        ppa_keywords = ["power purchase", "ppa", "generation agreement",
                                                       "wholesale power", "electricity purchase", "energy agreement"]

                                        if doc_link and any(kw in desc_lower for kw in ppa_keywords):
                                            href = doc_link.get("href", "")
                                            if href:
                                                if not href.startswith("http"):
                                                    href = f"https://www.sec.gov{href}"

                                                exhibit = {
                                                    "source": "SEC EDGAR",
                                                    "company": company_name,
                                                    "cik": cik,
                                                    "form": form,
                                                    "filing_date": dates[i],
                                                    "description": description,
                                                    "document_type": doc_type,
                                                    "url": href,
                                                    "country": "US",
                                                }
                                                all_exhibits.append(exhibit)
                                                print(f"      ✓ PPA Found: {description[:50]}...")

                            time.sleep(0.3)

                        except Exception as e:
                            pass

            else:
                print(f"    Error: {response.status_code}")

        except Exception as e:
            print(f"    Exception: {e}")

        time.sleep(1)

    print(f"\nTotal PPA exhibits found: {len(all_exhibits)}")
    client.close()
    return all_exhibits


def search_world_bank_ppas():
    """Search World Bank for PPAs."""
    print("\n" + "="*60)
    print("WORLD BANK PPP LIBRARY")
    print("="*60)

    client = httpx.Client(
        timeout=30.0,
        follow_redirects=True,
        headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
        }
    )

    results = []

    # Direct URLs to known PPA resources
    known_ppa_pages = [
        {
            "url": "https://ppp.worldbank.org/public-private-partnership/library/power-purchase-agreement-ppa-example-1",
            "title": "Power Purchase Agreement (PPA) (Example 1)",
            "description": "Sample PPA from Vietnam coal-fired power plant BOT project",
        },
        {
            "url": "https://ppp.worldbank.org/public-private-partnership/library/power-purchase-agreement-ppa-example-2-0",
            "title": "Power Purchase Agreement (PPA) (Example 2)",
            "description": "Pacificorp large scale power plant PPA",
        },
        {
            "url": "https://ppp.worldbank.org/public-private-partnership/library/standard-power-purchase-agreement-ppa-example-3",
            "title": "Standard Power Purchase Agreement (PPA) (Example 3)",
            "description": "Standard PPA template",
        },
        {
            "url": "https://ppp.worldbank.org/public-private-partnership/library/power-purchase-agreement-ppa-example-4-0",
            "title": "Power Purchase Agreement (PPA) (Example 4)",
            "description": "Concession Agreement for Power Generation",
        },
    ]

    for page in known_ppa_pages:
        print(f"\nFetching: {page['title'][:50]}...")

        try:
            response = client.get(page["url"])
            print(f"  Status: {response.status_code}")

            if response.status_code == 200:
                soup = BeautifulSoup(response.text, "lxml")

                # Find PDF download links
                pdf_links = []
                for link in soup.select("a[href*='.pdf'], a[href*='/files/']"):
                    href = link.get("href", "")
                    text = link.get_text(strip=True)

                    if href and ("pdf" in href.lower() or "files" in href):
                        if not href.startswith("http"):
                            href = urljoin(page["url"], href)

                        pdf_links.append({
                            "url": href,
                            "text": text or "PDF Document"
                        })

                # Extract page content for metadata
                content = soup.get_text()[:5000]

                result = {
                    "source": "World Bank PPP",
                    "title": page["title"],
                    "url": page["url"],
                    "description": page["description"],
                    "pdf_links": pdf_links,
                    "country": "International",
                }

                # Try to determine country from content
                if "vietnam" in content.lower():
                    result["country"] = "Vietnam"
                elif "india" in content.lower():
                    result["country"] = "India"
                elif "indonesia" in content.lower():
                    result["country"] = "Indonesia"

                results.append(result)

                for pdf in pdf_links:
                    print(f"    PDF: {pdf['text'][:40]} -> {pdf['url'][:40]}...")

        except Exception as e:
            print(f"  Error: {e}")

        time.sleep(1)

    # Search library
    print("\n\nSearching PPP Library for energy PPAs...")

    search_url = "https://ppp.worldbank.org/public-private-partnership/library"
    params = {"search_api_fulltext": "power purchase agreement energy"}

    try:
        response = client.get(search_url, params=params)
        if response.status_code == 200:
            soup = BeautifulSoup(response.text, "lxml")

            for item in soup.select(".views-row, article.node"):
                title_elem = item.select_one("h2 a, h3 a, .node-title a")
                if title_elem:
                    title = title_elem.get_text(strip=True)
                    url = title_elem.get("href", "")

                    if "ppa" in title.lower() or "power purchase" in title.lower() or "energy" in title.lower():
                        if not url.startswith("http"):
                            url = f"https://ppp.worldbank.org{url}"

                        results.append({
                            "source": "World Bank PPP",
                            "title": title,
                            "url": url,
                            "country": "International",
                        })
                        print(f"  Found: {title[:50]}...")

    except Exception as e:
        print(f"  Error: {e}")

    print(f"\nTotal World Bank results: {len(results)}")
    client.close()
    return results


def download_and_categorize_ppas(exhibits: list, max_downloads: int = 20):
    """Download PPA documents and extract detailed metadata."""
    print("\n" + "="*60)
    print("DOWNLOADING AND CATEGORIZING PPAs")
    print("="*60)

    client = httpx.Client(
        timeout=60.0,
        follow_redirects=True,
        headers={
            "User-Agent": "PPA-Research academic-research@university.edu",
        }
    )

    categorized = []
    downloaded = 0

    for exhibit in exhibits:
        if downloaded >= max_downloads:
            break

        url = exhibit.get("url", "")
        if not url:
            continue

        print(f"\n[{downloaded+1}/{max_downloads}] {exhibit.get('title', exhibit.get('description', 'Unknown'))[:50]}...")

        try:
            response = client.get(url)

            if response.status_code == 200:
                content_type = response.headers.get("content-type", "")
                content = response.content

                # Extract text based on content type
                if "html" in content_type or "text" in content_type:
                    soup = BeautifulSoup(response.text, "lxml")
                    text = soup.get_text(separator=" ", strip=True)
                else:
                    # For PDFs, we'd need PDF parsing (skipping for now)
                    text = response.text[:30000] if response.text else ""

                # Extract metadata
                title = exhibit.get("title", exhibit.get("description", "Unknown"))
                metadata = extract_ppa_metadata(text, title)

                # Determine document type
                doc_type = "Unknown"
                text_lower = text.lower()
                if "power purchase agreement" in text_lower or "ppa" in title.lower():
                    doc_type = "PPA"
                elif "amendment" in text_lower:
                    doc_type = "Amendment"
                elif "rate schedule" in text_lower:
                    doc_type = "Rate Schedule"

                record = {
                    "id": downloaded + 1,
                    "source": exhibit.get("source", "Unknown"),
                    "title": title[:100],
                    "url": url,
                    "document_type": doc_type,
                    "country": exhibit.get("country", "US"),
                    "state": metadata.get("state"),
                    "company": exhibit.get("company"),
                    "filing_date": exhibit.get("filing_date"),
                    "capacity_mw": metadata.get("capacity_mw"),
                    "term_years": metadata.get("term_years"),
                    "fuel_type": metadata.get("fuel_type"),
                    "parties": metadata.get("parties", []),
                    "tariff_cents_kwh": metadata.get("tariff_cents_kwh"),
                    "contract_value_usd": metadata.get("contract_value_usd"),
                    "content_length_bytes": len(content),
                }

                categorized.append(record)
                downloaded += 1

                # Print extracted info
                print(f"    Type: {doc_type}")
                print(f"    Capacity: {metadata.get('capacity_mw', 'N/A')} MW")
                print(f"    Term: {metadata.get('term_years', 'N/A')} years")
                print(f"    Fuel: {metadata.get('fuel_type', 'N/A')}")
                print(f"    State: {metadata.get('state', 'N/A')}")
                if metadata.get("parties"):
                    print(f"    Parties: {', '.join(metadata['parties'][:2])}")

                # Save to disk
                filename = f"data/raw/ppa_{downloaded:04d}.html"
                with open(filename, "wb") as f:
                    f.write(content)

                # Save metadata
                meta_filename = f"data/metadata/ppa_{downloaded:04d}.json"
                with open(meta_filename, "w") as f:
                    json.dump(record, f, indent=2)

        except Exception as e:
            print(f"    Error: {e}")

        time.sleep(1)

    print(f"\n\nDownloaded and categorized {len(categorized)} PPAs")
    client.close()
    return categorized


def generate_report(all_ppas: list):
    """Generate a summary report of all found PPAs."""
    print("\n" + "="*60)
    print("PPA COLLECTION REPORT")
    print("="*60)

    if not all_ppas:
        print("No PPAs collected.")
        return

    # Statistics
    total = len(all_ppas)
    by_source = {}
    by_country = {}
    by_fuel = {}
    by_state = {}
    with_capacity = []
    with_term = []

    for ppa in all_ppas:
        # Count by source
        source = ppa.get("source", "Unknown")
        by_source[source] = by_source.get(source, 0) + 1

        # Count by country
        country = ppa.get("country", "Unknown")
        by_country[country] = by_country.get(country, 0) + 1

        # Count by fuel type
        fuel = ppa.get("fuel_type")
        if fuel:
            by_fuel[fuel] = by_fuel.get(fuel, 0) + 1

        # Count by state
        state = ppa.get("state")
        if state:
            by_state[state] = by_state.get(state, 0) + 1

        # Track capacity
        capacity = ppa.get("capacity_mw")
        if capacity:
            with_capacity.append(capacity)

        # Track term
        term = ppa.get("term_years")
        if term:
            with_term.append(term)

    print(f"\nTotal PPAs Found: {total}")

    print("\n--- By Source ---")
    for source, count in sorted(by_source.items(), key=lambda x: x[1], reverse=True):
        print(f"  {source}: {count}")

    print("\n--- By Country ---")
    for country, count in sorted(by_country.items(), key=lambda x: x[1], reverse=True):
        print(f"  {country}: {count}")

    if by_fuel:
        print("\n--- By Fuel Type ---")
        for fuel, count in sorted(by_fuel.items(), key=lambda x: x[1], reverse=True):
            print(f"  {fuel}: {count}")

    if by_state:
        print("\n--- By US State ---")
        for state, count in sorted(by_state.items(), key=lambda x: x[1], reverse=True)[:10]:
            print(f"  {state}: {count}")

    if with_capacity:
        print(f"\n--- Capacity Statistics ---")
        print(f"  PPAs with capacity data: {len(with_capacity)}")
        print(f"  Total capacity: {sum(with_capacity):,.0f} MW")
        print(f"  Average capacity: {sum(with_capacity)/len(with_capacity):,.0f} MW")
        print(f"  Max capacity: {max(with_capacity):,.0f} MW")

    if with_term:
        print(f"\n--- Contract Term Statistics ---")
        print(f"  PPAs with term data: {len(with_term)}")
        print(f"  Average term: {sum(with_term)/len(with_term):.1f} years")

    # Detailed listing
    print("\n" + "="*60)
    print("DETAILED PPA LISTING")
    print("="*60)

    for i, ppa in enumerate(all_ppas[:30], 1):
        print(f"\n[{i}] {ppa.get('title', 'Unknown')[:70]}")
        print(f"    Source: {ppa.get('source', 'N/A')}")
        print(f"    Company: {ppa.get('company', 'N/A')}")
        print(f"    Location: {ppa.get('state', ppa.get('country', 'N/A'))}")
        print(f"    Filing Date: {ppa.get('filing_date', 'N/A')}")
        print(f"    Capacity: {ppa.get('capacity_mw', 'N/A')} MW")
        print(f"    Term: {ppa.get('term_years', 'N/A')} years")
        print(f"    Fuel Type: {ppa.get('fuel_type', 'N/A')}")
        print(f"    URL: {ppa.get('url', 'N/A')[:80]}")

    # Save full report
    report = {
        "generated_at": datetime.now().isoformat(),
        "total_ppas": total,
        "statistics": {
            "by_source": by_source,
            "by_country": by_country,
            "by_fuel": by_fuel,
            "by_state": by_state,
            "capacity_total_mw": sum(with_capacity) if with_capacity else 0,
            "capacity_avg_mw": sum(with_capacity)/len(with_capacity) if with_capacity else 0,
            "term_avg_years": sum(with_term)/len(with_term) if with_term else 0,
        },
        "ppas": all_ppas,
    }

    report_file = "data/reports/ppa_collection_report.json"
    with open(report_file, "w") as f:
        json.dump(report, f, indent=2)

    print(f"\n\nFull report saved to: {report_file}")

    return report


def main():
    """Run full PPA collection and categorization."""
    print("="*60)
    print("PPA FINDING ENGINE - COLLECTION RUN")
    print(f"Started: {datetime.now().isoformat()}")
    print("="*60)

    all_results = []

    # 1. SEC EDGAR Company Filings
    sec_exhibits = search_sec_company_filings()
    all_results.extend(sec_exhibits)

    # 2. World Bank PPAs
    wb_results = search_world_bank_ppas()
    all_results.extend(wb_results)

    # 3. SEC HTML Search (as backup)
    # sec_html = search_sec_edgar_html()
    # all_results.extend(sec_html)

    print(f"\n\nTotal items to process: {len(all_results)}")

    # Download and categorize
    if all_results:
        categorized = download_and_categorize_ppas(all_results, max_downloads=25)

        # Generate report
        generate_report(categorized)

    print("\n" + "="*60)
    print("COLLECTION COMPLETE")
    print("="*60)


if __name__ == "__main__":
    main()
