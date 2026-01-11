#!/usr/bin/env python3
"""
Direct SEC EDGAR search for Power Purchase Agreements.
Uses multiple strategies to find actual PPA documents.
"""

import json
import re
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, quote_plus

import httpx
from bs4 import BeautifulSoup

Path("data/raw/sec").mkdir(parents=True, exist_ok=True)
Path("data/metadata/sec").mkdir(parents=True, exist_ok=True)

def get_client():
    """Get properly configured HTTP client for SEC."""
    return httpx.Client(
        timeout=30.0,
        follow_redirects=True,
        headers={
            "User-Agent": "PPA-Research academic-research@university.edu",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
    )


def search_edgar_fulltext(query: str, max_results: int = 100):
    """
    Search SEC EDGAR using the full-text search interface.
    """
    print(f"\nSearching EDGAR for: {query}")

    client = get_client()
    results = []

    # Use the EDGAR full-text search - requires form post
    search_url = "https://efts.sec.gov/LATEST/search-index"

    try:
        # Try the JSON API first
        payload = {
            "q": query,
            "dateRange": "custom",
            "startdt": "2010-01-01",
            "enddt": "2025-12-31",
            "category": "full-text",
        }

        response = client.post(
            search_url,
            json=payload,
            headers={
                "User-Agent": "PPA-Research academic-research@university.edu",
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
        )

        print(f"  Status: {response.status_code}")

        if response.status_code == 200:
            data = response.json()
            total = data.get("hits", {}).get("total", {}).get("value", 0)
            print(f"  Total hits: {total}")

            hits = data.get("hits", {}).get("hits", [])
            for hit in hits[:max_results]:
                source = hit.get("_source", {})
                results.append({
                    "company": source.get("display_names", [""])[0],
                    "form": source.get("form", ""),
                    "date": source.get("file_date", ""),
                    "description": source.get("file_description", ""),
                    "accession": source.get("adsh", ""),
                    "cik": source.get("ciks", [""])[0] if source.get("ciks") else "",
                })

    except Exception as e:
        print(f"  API Error: {e}")

    client.close()
    return results


def search_specific_exhibits():
    """
    Search for specific exhibit types that commonly contain PPAs.
    """
    print("\n" + "="*60)
    print("SEARCHING FOR PPA EXHIBITS IN SEC FILINGS")
    print("="*60)

    client = get_client()

    # Known utility companies with coal assets and their CIKs
    companies = [
        ("Duke Energy", "1326160"),
        ("Southern Company", "92122"),
        ("American Electric Power", "4904"),
        ("Dominion Energy", "715957"),
        ("Entergy", "65984"),
        ("FirstEnergy", "1031296"),
        ("Xcel Energy", "72903"),
        ("Vistra", "1692819"),
        ("NRG Energy", "1013871"),
        ("Talen Energy", "1622536"),
        ("Berkshire Hathaway Energy", "1081316"),
        ("Alliant Energy", "352541"),
    ]

    all_ppas = []

    for company_name, cik in companies:
        print(f"\n--- {company_name} (CIK: {cik}) ---")

        # Get company's filing history
        url = f"https://data.sec.gov/submissions/CIK{cik.zfill(10)}.json"

        try:
            response = client.get(url)
            if response.status_code != 200:
                print(f"  Error: {response.status_code}")
                continue

            data = response.json()
            filings = data.get("filings", {}).get("recent", {})

            forms = filings.get("form", [])
            accessions = filings.get("accessionNumber", [])
            dates = filings.get("filingDate", [])
            descriptions = filings.get("primaryDocDescription", [])

            # Look for 10-K filings (annual reports with exhibits)
            for i, form in enumerate(forms):
                if form not in ["10-K", "10-K/A"]:
                    continue

                accession = accessions[i]
                filing_date = dates[i]

                print(f"  Checking {form} from {filing_date}...")

                # Get filing details
                accession_clean = accession.replace("-", "")
                filing_url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession_clean}"

                # Try to get filing index JSON
                index_url = f"https://data.sec.gov/submissions/000{accession.replace('-', '')}.json"

                try:
                    idx_resp = client.get(f"{filing_url}/{accession}-index.json")
                    if idx_resp.status_code == 200:
                        idx_data = idx_resp.json()
                        items = idx_data.get("directory", {}).get("item", [])

                        for item in items:
                            name = item.get("name", "")
                            size = item.get("size", 0)

                            # Look for EX-10 exhibits (material contracts)
                            if name.lower().startswith("ex") or "-ex" in name.lower():
                                doc_url = f"{filing_url}/{name}"

                                all_ppas.append({
                                    "source": "SEC EDGAR",
                                    "company": company_name,
                                    "cik": cik,
                                    "form": form,
                                    "filing_date": filing_date,
                                    "exhibit": name,
                                    "url": doc_url,
                                    "size": size,
                                })
                                print(f"    Exhibit: {name} ({size} bytes)")

                except Exception as e:
                    pass

                time.sleep(0.2)

                # Only check last 3 years of 10-Ks
                if filing_date < "2022-01-01":
                    break

        except Exception as e:
            print(f"  Exception: {e}")

        time.sleep(1)

    print(f"\nTotal exhibits found: {len(all_ppas)}")
    client.close()
    return all_ppas


def download_and_analyze_exhibits(exhibits: list, max_downloads: int = 30):
    """
    Download exhibits and search for PPA-related content.
    """
    print("\n" + "="*60)
    print("DOWNLOADING AND ANALYZING EXHIBITS")
    print("="*60)

    client = get_client()
    ppa_documents = []

    # PPA keywords to search for
    ppa_keywords = [
        "power purchase agreement",
        "electricity purchase agreement",
        "generation agreement",
        "wholesale power",
        "capacity purchase",
        "energy agreement",
        "offtake agreement",
    ]

    coal_keywords = ["coal", "thermal", "baseload", "fossil", "steam electric"]

    downloads = 0

    for exhibit in exhibits:
        if downloads >= max_downloads:
            break

        url = exhibit.get("url", "")
        if not url:
            continue

        name = exhibit.get("exhibit", "")
        company = exhibit.get("company", "")

        print(f"\n[{downloads+1}] Checking {company}: {name}...")

        try:
            response = client.get(url)

            if response.status_code == 200:
                content = response.text[:100000]  # First 100k chars
                content_lower = content.lower()

                # Check if it's a PPA
                is_ppa = any(kw in content_lower for kw in ppa_keywords)
                is_coal = any(kw in content_lower for kw in coal_keywords)

                if is_ppa:
                    print(f"    ✓ PPA FOUND!")

                    # Extract metadata
                    metadata = extract_ppa_details(content)

                    ppa_doc = {
                        **exhibit,
                        "is_ppa": True,
                        "is_coal_related": is_coal,
                        **metadata,
                    }
                    ppa_documents.append(ppa_doc)

                    # Save document
                    filename = f"data/raw/sec/{exhibit['cik']}_{name.replace('/', '_')}"
                    with open(filename, "w") as f:
                        f.write(content)

                    print(f"    Capacity: {metadata.get('capacity_mw', 'N/A')} MW")
                    print(f"    Term: {metadata.get('term_years', 'N/A')} years")
                    print(f"    Fuel: {metadata.get('fuel_type', 'N/A')}")
                    print(f"    Coal-related: {is_coal}")

                    downloads += 1

        except Exception as e:
            print(f"    Error: {e}")

        time.sleep(0.5)

    print(f"\nTotal PPAs identified: {len(ppa_documents)}")
    client.close()
    return ppa_documents


def extract_ppa_details(text: str) -> dict:
    """Extract structured details from PPA text."""
    details = {
        "capacity_mw": None,
        "term_years": None,
        "fuel_type": None,
        "state": None,
        "parties": [],
        "effective_date": None,
        "price_per_mwh": None,
    }

    # Capacity
    for pattern in [
        r'(\d{1,5}(?:,\d{3})*(?:\.\d+)?)\s*(?:MW|megawatt)',
        r'capacity[:\s]+(\d{1,5}(?:,\d{3})*)\s*(?:MW)?',
        r'(\d{1,4})\s*megawatt',
    ]:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            try:
                details["capacity_mw"] = float(match.group(1).replace(",", ""))
                break
            except:
                pass

    # Term
    for pattern in [
        r'(?:initial\s+)?term[:\s]+(\d+)\s*years?',
        r'(\d+)[\s-]year\s+term',
        r'for\s+(?:a\s+)?(?:period\s+of\s+)?(\d+)\s*years?',
    ]:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            try:
                details["term_years"] = int(match.group(1))
                break
            except:
                pass

    # Fuel type
    text_lower = text.lower()
    if "coal" in text_lower or "thermal coal" in text_lower:
        details["fuel_type"] = "coal"
    elif "natural gas" in text_lower or "gas-fired" in text_lower:
        details["fuel_type"] = "natural_gas"
    elif "nuclear" in text_lower:
        details["fuel_type"] = "nuclear"
    elif "solar" in text_lower:
        details["fuel_type"] = "solar"
    elif "wind" in text_lower:
        details["fuel_type"] = "wind"

    # US State
    states = [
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
    for state in states:
        if state in text:
            details["state"] = state
            break

    # Price per MWh
    for pattern in [
        r'\$\s*(\d+(?:\.\d+)?)\s*(?:per\s+)?MWh',
        r'(\d+(?:\.\d+)?)\s*(?:dollars?\s+)?per\s+MWh',
    ]:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            try:
                details["price_per_mwh"] = float(match.group(1))
                break
            except:
                pass

    return details


def search_ferc_directly():
    """Search FERC for PPAs using their document search."""
    print("\n" + "="*60)
    print("SEARCHING FERC ELIBRARY")
    print("="*60)

    client = get_client()
    results = []

    # FERC eLibrary search
    base_url = "https://elibrary.ferc.gov/eLibrary/search"

    queries = [
        "power purchase agreement",
        "coal generation",
        "wholesale power contract",
    ]

    for query in queries:
        print(f"\nSearching: {query}")

        try:
            response = client.get(
                base_url,
                params={
                    "q": query,
                    "searchType": "simple",
                }
            )

            print(f"  Status: {response.status_code}")

            if response.status_code == 200:
                soup = BeautifulSoup(response.text, "lxml")

                # Parse results
                for link in soup.select("a"):
                    href = link.get("href", "")
                    text = link.get_text(strip=True)

                    if "document" in href.lower() or "docket" in href.lower():
                        if len(text) > 15:
                            results.append({
                                "source": "FERC",
                                "title": text[:100],
                                "url": href if href.startswith("http") else f"https://elibrary.ferc.gov{href}",
                            })
                            print(f"    Found: {text[:50]}...")

        except Exception as e:
            print(f"  Error: {e}")

        time.sleep(2)

    print(f"\nTotal FERC results: {len(results)}")
    client.close()
    return results


def generate_ppa_report(ppas: list):
    """Generate final report of found PPAs."""
    print("\n" + "="*60)
    print("PPA COLLECTION REPORT")
    print("="*60)

    if not ppas:
        print("No PPAs found.")
        return

    # Statistics
    total = len(ppas)
    coal_ppas = [p for p in ppas if p.get("is_coal_related") or p.get("fuel_type") == "coal"]
    with_capacity = [p for p in ppas if p.get("capacity_mw")]
    with_term = [p for p in ppas if p.get("term_years")]

    print(f"\nTotal PPAs Found: {total}")
    print(f"Coal-related PPAs: {len(coal_ppas)}")

    if with_capacity:
        total_capacity = sum(p["capacity_mw"] for p in with_capacity)
        print(f"\nCapacity Data:")
        print(f"  PPAs with capacity: {len(with_capacity)}")
        print(f"  Total capacity: {total_capacity:,.0f} MW")
        print(f"  Average: {total_capacity/len(with_capacity):,.0f} MW")

    if with_term:
        avg_term = sum(p["term_years"] for p in with_term) / len(with_term)
        print(f"\nContract Terms:")
        print(f"  PPAs with term data: {len(with_term)}")
        print(f"  Average term: {avg_term:.1f} years")

    # By company
    by_company = {}
    for p in ppas:
        company = p.get("company", "Unknown")
        by_company[company] = by_company.get(company, 0) + 1

    print("\nBy Company:")
    for company, count in sorted(by_company.items(), key=lambda x: x[1], reverse=True):
        print(f"  {company}: {count}")

    # Detailed listing
    print("\n" + "="*60)
    print("DETAILED PPA LISTING")
    print("="*60)

    for i, ppa in enumerate(ppas, 1):
        print(f"\n[{i}] {ppa.get('company', 'Unknown')} - {ppa.get('exhibit', ppa.get('title', 'Unknown'))}")
        print(f"    Filing Date: {ppa.get('filing_date', 'N/A')}")
        print(f"    Capacity: {ppa.get('capacity_mw', 'N/A')} MW")
        print(f"    Term: {ppa.get('term_years', 'N/A')} years")
        print(f"    Fuel Type: {ppa.get('fuel_type', 'N/A')}")
        print(f"    State: {ppa.get('state', 'N/A')}")
        print(f"    Coal-related: {ppa.get('is_coal_related', 'N/A')}")
        print(f"    URL: {ppa.get('url', 'N/A')[:80]}")

    # Save report
    report = {
        "generated_at": datetime.now().isoformat(),
        "total_ppas": total,
        "coal_ppas": len(coal_ppas),
        "total_capacity_mw": sum(p.get("capacity_mw", 0) for p in ppas if p.get("capacity_mw")),
        "ppas": ppas,
    }

    with open("data/reports/sec_ppa_report.json", "w") as f:
        json.dump(report, f, indent=2)

    print(f"\n\nReport saved to: data/reports/sec_ppa_report.json")


def main():
    print("="*60)
    print("SEC EDGAR PPA SEARCH")
    print(f"Started: {datetime.now().isoformat()}")
    print("="*60)

    # Search for exhibits
    exhibits = search_specific_exhibits()

    # Download and analyze
    if exhibits:
        ppas = download_and_analyze_exhibits(exhibits, max_downloads=50)

        # Generate report
        if ppas:
            generate_ppa_report(ppas)

    print("\nDone!")


if __name__ == "__main__":
    main()
