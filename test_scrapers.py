#!/usr/bin/env python3
"""
Test script for PPA Finding Engine scrapers.
Tests each source and extracts/categorizes found PPAs.
"""

import json
import re
import time
from datetime import datetime
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

# Create output directories
Path("data/raw").mkdir(parents=True, exist_ok=True)
Path("data/metadata").mkdir(parents=True, exist_ok=True)
Path("data/reports").mkdir(parents=True, exist_ok=True)

# Results storage
all_ppas = []


def extract_ppa_metadata(text: str, title: str = "") -> dict:
    """Extract metadata from PPA text content."""
    metadata = {
        "capacity_mw": None,
        "contract_value": None,
        "term_years": None,
        "parties": [],
        "plant_name": None,
        "fuel_type": None,
        "state": None,
        "effective_date": None,
    }

    # Extract capacity (MW)
    capacity_patterns = [
        r'(\d{1,5}(?:,\d{3})*(?:\.\d+)?)\s*(?:MW|megawatt)',
        r'capacity\s+of\s+(\d{1,5}(?:,\d{3})*(?:\.\d+)?)',
        r'(\d{1,5}(?:,\d{3})*)\s*MW',
    ]
    for pattern in capacity_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            capacity = match.group(1).replace(',', '')
            metadata["capacity_mw"] = float(capacity)
            break

    # Extract term/duration
    term_patterns = [
        r'term\s+of\s+(\d+)\s*years?',
        r'(\d+)[\s-]*year\s+term',
        r'for\s+a\s+period\s+of\s+(\d+)\s*years?',
    ]
    for pattern in term_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            metadata["term_years"] = int(match.group(1))
            break

    # Extract dollar amounts
    value_patterns = [
        r'\$\s*(\d{1,3}(?:,\d{3})*(?:\.\d+)?)\s*(?:million|MM|M\b)',
        r'\$\s*(\d{1,3}(?:,\d{3})*(?:\.\d+)?)\s*(?:billion|B\b)',
    ]
    for pattern in value_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            value = float(match.group(1).replace(',', ''))
            if 'billion' in pattern.lower() or 'B\\b' in pattern:
                value *= 1000
            metadata["contract_value"] = f"${value}M"
            break

    # Detect fuel type
    fuel_keywords = {
        "coal": ["coal", "coal-fired", "thermal coal"],
        "natural_gas": ["natural gas", "gas-fired", "combined cycle", "CCGT"],
        "nuclear": ["nuclear"],
        "hydro": ["hydro", "hydroelectric"],
    }
    text_lower = text.lower()
    for fuel, keywords in fuel_keywords.items():
        if any(kw in text_lower for kw in keywords):
            metadata["fuel_type"] = fuel
            break

    # Extract state (US)
    us_states = [
        "Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado",
        "Connecticut", "Delaware", "Florida", "Georgia", "Hawaii", "Idaho",
        "Illinois", "Indiana", "Iowa", "Kansas", "Kentucky", "Louisiana",
        "Maine", "Maryland", "Massachusetts", "Michigan", "Minnesota",
        "Mississippi", "Missouri", "Montana", "Nebraska", "Nevada",
        "New Hampshire", "New Jersey", "New Mexico", "New York",
        "North Carolina", "North Dakota", "Ohio", "Oklahoma", "Oregon",
        "Pennsylvania", "Rhode Island", "South Carolina", "South Dakota",
        "Tennessee", "Texas", "Utah", "Vermont", "Virginia", "Washington",
        "West Virginia", "Wisconsin", "Wyoming"
    ]
    for state in us_states:
        if state in text:
            metadata["state"] = state
            break

    return metadata


def test_sec_edgar():
    """Test SEC EDGAR full-text search for PPAs."""
    print("\n" + "="*60)
    print("TESTING SEC EDGAR")
    print("="*60)

    client = httpx.Client(
        timeout=30.0,
        headers={
            "User-Agent": "PPA-Research-Bot/1.0 (Academic Research)",
            "Accept": "application/json",
        }
    )

    # SEC EDGAR full-text search API
    search_url = "https://efts.sec.gov/LATEST/search-index"

    queries = [
        '"power purchase agreement" coal',
        '"PPA" "thermal power"',
        '"generation agreement" coal-fired',
    ]

    results = []

    for query in queries:
        print(f"\nSearching: {query}")

        try:
            payload = {
                "q": query,
                "dateRange": "custom",
                "startdt": "2015-01-01",
                "enddt": "2025-12-31",
                "forms": ["10-K", "10-Q", "8-K"],
            }

            response = client.post(search_url, json=payload)

            if response.status_code == 200:
                data = response.json()
                hits = data.get("hits", {}).get("hits", [])
                print(f"  Found {len(hits)} results")

                for hit in hits[:10]:  # Process first 10 per query
                    source = hit.get("_source", {})
                    result = {
                        "source": "SEC EDGAR",
                        "title": source.get("display_names", ["Unknown"])[0] if source.get("display_names") else "Unknown",
                        "company": source.get("display_names", ["Unknown"])[0] if source.get("display_names") else "Unknown",
                        "form_type": source.get("form", ""),
                        "date": source.get("file_date", ""),
                        "cik": source.get("ciks", [""])[0] if source.get("ciks") else "",
                        "accession": source.get("adsh", ""),
                        "file_description": source.get("file_description", ""),
                    }
                    results.append(result)

            else:
                print(f"  Error: {response.status_code}")

        except Exception as e:
            print(f"  Exception: {e}")

        time.sleep(1)  # Rate limiting

    # Deduplicate
    seen = set()
    unique_results = []
    for r in results:
        key = (r["company"], r["accession"])
        if key not in seen:
            seen.add(key)
            unique_results.append(r)

    print(f"\nTotal unique SEC EDGAR results: {len(unique_results)}")

    # Show top results
    for i, r in enumerate(unique_results[:15]):
        print(f"\n  [{i+1}] {r['company']}")
        print(f"      Form: {r['form_type']} | Date: {r['date']}")
        print(f"      Description: {r['file_description'][:80]}..." if r['file_description'] else "")

    client.close()
    return unique_results


def test_sec_edgar_direct():
    """Test SEC EDGAR by searching specific utility companies."""
    print("\n" + "="*60)
    print("TESTING SEC EDGAR - DIRECT COMPANY SEARCH")
    print("="*60)

    client = httpx.Client(
        timeout=30.0,
        headers={
            "User-Agent": "PPA-Research-Bot/1.0 (Academic Research)",
            "Accept": "text/html,application/xhtml+xml",
        }
    )

    # Major utility companies with coal assets
    companies = [
        ("Duke Energy", "1326160"),
        ("Southern Company", "92122"),
        ("American Electric Power", "4904"),
        ("Xcel Energy", "72903"),
        ("FirstEnergy", "1031296"),
        ("Entergy", "65984"),
        ("Vistra Corp", "1692819"),
        ("NRG Energy", "1013871"),
    ]

    all_exhibits = []

    for company_name, cik in companies[:5]:  # Test first 5
        print(f"\nSearching {company_name} (CIK: {cik})...")

        # Get recent 10-K filings
        filings_url = f"https://data.sec.gov/submissions/CIK{cik.zfill(10)}.json"

        try:
            response = client.get(filings_url)
            if response.status_code == 200:
                data = response.json()
                filings = data.get("filings", {}).get("recent", {})

                forms = filings.get("form", [])
                accessions = filings.get("accessionNumber", [])
                dates = filings.get("filingDate", [])

                # Find 10-K filings
                for i, form in enumerate(forms[:50]):
                    if form in ["10-K", "10-K/A"]:
                        accession = accessions[i].replace("-", "")
                        filing_date = dates[i]

                        # Get filing index
                        index_url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/index.json"
                        idx_response = client.get(index_url)

                        if idx_response.status_code == 200:
                            idx_data = idx_response.json()
                            items = idx_data.get("directory", {}).get("item", [])

                            for item in items:
                                name = item.get("name", "").lower()
                                # Look for exhibits that might be PPAs
                                if "ex10" in name or "ex-10" in name:
                                    desc = item.get("description", "").lower()
                                    if any(kw in desc for kw in ["purchase", "agreement", "ppa", "power", "generation"]):
                                        exhibit = {
                                            "source": "SEC EDGAR",
                                            "company": company_name,
                                            "cik": cik,
                                            "form": form,
                                            "filing_date": filing_date,
                                            "exhibit": item.get("name"),
                                            "description": item.get("description", ""),
                                            "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{item.get('name')}",
                                        }
                                        all_exhibits.append(exhibit)
                                        print(f"    Found: {item.get('description', 'Unknown')[:60]}")

                        time.sleep(0.5)  # Rate limit

        except Exception as e:
            print(f"  Error: {e}")

        time.sleep(1)

    print(f"\nTotal exhibits found: {len(all_exhibits)}")
    client.close()
    return all_exhibits


def test_ferc_search():
    """Test FERC eLibrary search."""
    print("\n" + "="*60)
    print("TESTING FERC eLIBRARY")
    print("="*60)

    client = httpx.Client(
        timeout=30.0,
        follow_redirects=True,
        headers={
            "User-Agent": "PPA-Research-Bot/1.0 (Academic Research)",
        }
    )

    # FERC search URL
    base_url = "https://elibrary.ferc.gov/eLibrary/search"

    results = []

    # Try different search approaches
    search_terms = [
        "power purchase agreement coal",
        "PPA thermal",
        "coal generation agreement",
    ]

    for term in search_terms:
        print(f"\nSearching FERC for: {term}")

        try:
            # FERC search with text parameter
            params = {
                "textsearch": term,
                "category": "submittal",
            }

            response = client.get(base_url, params=params)
            print(f"  Status: {response.status_code}")

            if response.status_code == 200:
                soup = BeautifulSoup(response.text, "lxml")

                # Look for result items
                for row in soup.select("tr.odd, tr.even, .search-result, .result-row"):
                    title_elem = row.select_one("a")
                    if title_elem:
                        results.append({
                            "source": "FERC",
                            "title": title_elem.get_text(strip=True),
                            "url": title_elem.get("href", ""),
                        })

                # Alternative: look for any table rows with links
                if not results:
                    for link in soup.select("table a"):
                        text = link.get_text(strip=True)
                        if len(text) > 10:  # Filter out navigation links
                            results.append({
                                "source": "FERC",
                                "title": text[:100],
                                "url": link.get("href", ""),
                            })

        except Exception as e:
            print(f"  Exception: {e}")

        time.sleep(2)

    print(f"\nTotal FERC results: {len(results)}")
    for r in results[:10]:
        print(f"  - {r['title'][:70]}...")

    client.close()
    return results


def test_world_bank():
    """Test World Bank PPP Library."""
    print("\n" + "="*60)
    print("TESTING WORLD BANK PPP LIBRARY")
    print("="*60)

    client = httpx.Client(
        timeout=30.0,
        follow_redirects=True,
        headers={
            "User-Agent": "PPA-Research-Bot/1.0 (Academic Research)",
        }
    )

    results = []

    # World Bank PPP Library search
    library_url = "https://ppp.worldbank.org/public-private-partnership/library"

    print(f"\nFetching World Bank PPP Library...")

    try:
        response = client.get(library_url)
        print(f"  Status: {response.status_code}")

        if response.status_code == 200:
            soup = BeautifulSoup(response.text, "lxml")

            # Find library items
            for item in soup.select("article, .views-row, .node"):
                title_elem = item.select_one("h2 a, h3 a, .title a")
                if title_elem:
                    title = title_elem.get_text(strip=True)
                    url = title_elem.get("href", "")

                    # Check if related to power/energy
                    if any(kw in title.lower() for kw in ["power", "energy", "ppa", "electricity", "generation"]):
                        if not url.startswith("http"):
                            url = f"https://ppp.worldbank.org{url}"

                        results.append({
                            "source": "World Bank PPP",
                            "title": title,
                            "url": url,
                        })
                        print(f"    Found: {title[:60]}...")

    except Exception as e:
        print(f"  Exception: {e}")

    # Also check known PPA pages
    known_urls = [
        "https://ppp.worldbank.org/public-private-partnership/library/power-purchase-agreement-ppa-example-1",
        "https://ppp.worldbank.org/public-private-partnership/sector/energy/energy-power-agreements/power-purchase-agreements",
    ]

    for url in known_urls:
        print(f"\nChecking known URL: {url[:50]}...")
        try:
            response = client.get(url)
            if response.status_code == 200:
                soup = BeautifulSoup(response.text, "lxml")
                title = soup.select_one("h1")
                if title:
                    results.append({
                        "source": "World Bank PPP",
                        "title": title.get_text(strip=True),
                        "url": url,
                    })
                    print(f"    Found: {title.get_text(strip=True)[:60]}")

                # Find PDF links
                for link in soup.select("a[href$='.pdf']"):
                    href = link.get("href", "")
                    text = link.get_text(strip=True) or "PDF Document"
                    if href:
                        if not href.startswith("http"):
                            href = f"https://ppp.worldbank.org{href}"
                        results.append({
                            "source": "World Bank PPP",
                            "title": f"[PDF] {text}",
                            "url": href,
                            "type": "pdf",
                        })
                        print(f"    PDF: {text[:50]}")

        except Exception as e:
            print(f"    Error: {e}")

        time.sleep(1)

    print(f"\nTotal World Bank results: {len(results)}")
    client.close()
    return results


def test_global_energy_monitor():
    """Download Global Energy Monitor coal plant data as reference."""
    print("\n" + "="*60)
    print("FETCHING GLOBAL ENERGY MONITOR DATA")
    print("="*60)

    client = httpx.Client(
        timeout=60.0,
        follow_redirects=True,
        headers={
            "User-Agent": "PPA-Research-Bot/1.0 (Academic Research)",
        }
    )

    # GEM Coal Plant Tracker data page
    data_url = "https://globalenergymonitor.org/projects/global-coal-plant-tracker/download-data/"

    print(f"\nFetching GEM data page...")

    try:
        response = client.get(data_url)
        print(f"  Status: {response.status_code}")

        if response.status_code == 200:
            soup = BeautifulSoup(response.text, "lxml")

            # Find download links
            for link in soup.select("a[href*='.xlsx'], a[href*='.csv']"):
                href = link.get("href", "")
                text = link.get_text(strip=True)
                print(f"    Data file: {text} -> {href[:60]}...")

    except Exception as e:
        print(f"  Exception: {e}")

    client.close()


def download_and_analyze_ppas(exhibits: list):
    """Download actual PPA documents and extract metadata."""
    print("\n" + "="*60)
    print("DOWNLOADING AND ANALYZING PPAs")
    print("="*60)

    client = httpx.Client(
        timeout=60.0,
        follow_redirects=True,
        headers={
            "User-Agent": "PPA-Research-Bot/1.0 (Academic Research)",
        }
    )

    analyzed_ppas = []

    for exhibit in exhibits[:10]:  # Analyze first 10
        url = exhibit.get("url", "")
        if not url:
            continue

        print(f"\nDownloading: {exhibit.get('description', 'Unknown')[:50]}...")

        try:
            response = client.get(url)

            if response.status_code == 200:
                content_type = response.headers.get("content-type", "")

                # Get text content
                if "text/html" in content_type:
                    soup = BeautifulSoup(response.text, "lxml")
                    text = soup.get_text()
                elif "text/plain" in content_type:
                    text = response.text
                else:
                    text = response.text[:50000]  # First 50k chars for analysis

                # Extract metadata
                metadata = extract_ppa_metadata(text, exhibit.get("description", ""))

                ppa_record = {
                    **exhibit,
                    **metadata,
                    "content_length": len(response.content),
                    "analyzed": True,
                }

                analyzed_ppas.append(ppa_record)

                # Print findings
                print(f"    Capacity: {metadata.get('capacity_mw', 'Unknown')} MW")
                print(f"    Term: {metadata.get('term_years', 'Unknown')} years")
                print(f"    Fuel: {metadata.get('fuel_type', 'Unknown')}")
                print(f"    State: {metadata.get('state', 'Unknown')}")

        except Exception as e:
            print(f"    Error: {e}")

        time.sleep(1)

    client.close()
    return analyzed_ppas


def main():
    """Run all tests and compile results."""
    print("="*60)
    print("PPA FINDING ENGINE - TEST RUN")
    print(f"Started: {datetime.now().isoformat()}")
    print("="*60)

    all_results = {
        "sec_edgar": [],
        "sec_edgar_exhibits": [],
        "ferc": [],
        "world_bank": [],
        "analyzed_ppas": [],
    }

    # Run tests
    all_results["sec_edgar"] = test_sec_edgar()
    all_results["sec_edgar_exhibits"] = test_sec_edgar_direct()
    all_results["ferc"] = test_ferc_search()
    all_results["world_bank"] = test_world_bank()
    test_global_energy_monitor()

    # Download and analyze some PPAs
    if all_results["sec_edgar_exhibits"]:
        all_results["analyzed_ppas"] = download_and_analyze_ppas(all_results["sec_edgar_exhibits"])

    # Summary
    print("\n" + "="*60)
    print("SUMMARY")
    print("="*60)

    total = 0
    for source, results in all_results.items():
        count = len(results)
        total += count
        print(f"  {source}: {count} items")

    print(f"\nTotal items found: {total}")

    # Save results
    output_file = Path("data/reports/test_results.json")
    with open(output_file, "w") as f:
        json.dump(all_results, f, indent=2, default=str)

    print(f"\nResults saved to: {output_file}")

    return all_results


if __name__ == "__main__":
    main()
