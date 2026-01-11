#!/usr/bin/env python3
"""
Deep SEC EDGAR search - Search for PPAs in recent filings using the full-text search.
"""

import json
import re
import time
from datetime import datetime
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

Path("data/raw/sec_deep").mkdir(parents=True, exist_ok=True)
Path("data/reports").mkdir(parents=True, exist_ok=True)


def extract_metadata(text: str) -> dict:
    """Extract PPA metadata from text content."""
    meta = {
        "capacity_mw": None,
        "term_years": None,
        "fuel_type": None,
        "state": None,
        "country": "United States",
        "price_per_mwh": None,
    }

    if not text:
        return meta

    text_lower = text.lower()

    # Capacity
    for pattern in [
        r'(\d{1,5}(?:,\d{3})*(?:\.\d+)?)\s*(?:MW|megawatts?)',
        r'(?:capacity|output)[:\s]+(\d{1,5}(?:,\d{3})*)\s*(?:MW)?',
    ]:
        m = re.search(pattern, text, re.I)
        if m:
            try:
                cap = float(m.group(1).replace(",", ""))
                if cap > 0:
                    meta["capacity_mw"] = cap
                    break
            except:
                pass

    # Term
    for pattern in [
        r'(?:initial\s+)?term[:\s]+(\d+)\s*years?',
        r'(\d+)[\s-]year\s+term',
    ]:
        m = re.search(pattern, text, re.I)
        if m:
            try:
                term = int(m.group(1))
                if 1 <= term <= 50:
                    meta["term_years"] = term
                    break
            except:
                pass

    # Fuel type
    if any(k in text_lower for k in ["coal", "coal-fired", "lignite"]):
        meta["fuel_type"] = "coal"
    elif any(k in text_lower for k in ["natural gas", "gas-fired", "ccgt"]):
        meta["fuel_type"] = "natural_gas"
    elif any(k in text_lower for k in ["nuclear"]):
        meta["fuel_type"] = "nuclear"
    elif any(k in text_lower for k in ["solar", "photovoltaic"]):
        meta["fuel_type"] = "solar"
    elif any(k in text_lower for k in ["wind"]):
        meta["fuel_type"] = "wind"

    # US States
    us_states = [
        "Alabama", "Arizona", "Arkansas", "California", "Colorado", "Connecticut",
        "Florida", "Georgia", "Illinois", "Indiana", "Iowa", "Kansas", "Kentucky",
        "Louisiana", "Maryland", "Massachusetts", "Michigan", "Minnesota", "Mississippi",
        "Missouri", "Montana", "Nebraska", "Nevada", "New Jersey", "New Mexico",
        "New York", "North Carolina", "Ohio", "Oklahoma", "Oregon", "Pennsylvania",
        "South Carolina", "Tennessee", "Texas", "Utah", "Virginia", "Washington",
        "West Virginia", "Wisconsin", "Wyoming"
    ]
    for state in us_states:
        if state.lower() in text_lower:
            meta["state"] = state
            break

    return meta


def search_sec_efts():
    """Search SEC EDGAR Full-Text Search for PPAs."""
    print("\n" + "="*60)
    print("SEC EDGAR FULL-TEXT SEARCH")
    print("="*60)

    client = httpx.Client(
        timeout=30.0,
        headers={
            "User-Agent": "PPA-Research academic@research.edu",
            "Accept": "application/json",
        }
    )

    ppas = []

    # Search queries
    queries = [
        '"power purchase agreement"',
        '"wholesale power contract"',
        '"generation agreement"',
        '"electricity purchase agreement"',
        '"PPA" AND "coal"',
        '"power supply agreement"',
    ]

    search_url = "https://efts.sec.gov/LATEST/search-index"

    for query in queries:
        print(f"\nSearching: {query}")

        try:
            # POST search request
            payload = {
                "q": query,
                "dateRange": "custom",
                "startdt": "2020-01-01",
                "enddt": "2025-12-31",
                "forms": ["10-K", "8-K", "10-Q", "S-1"],
                "from": 0,
                "size": 50,
            }

            response = client.post(search_url, json=payload)

            if response.status_code == 200:
                data = response.json()

                total_info = data.get("hits", {}).get("total", {})
                if isinstance(total_info, dict):
                    total = total_info.get("value", 0)
                else:
                    total = total_info

                print(f"  Total hits: {total}")

                hits = data.get("hits", {}).get("hits", [])
                for hit in hits:
                    src = hit.get("_source", {})

                    company = src.get("display_names", ["Unknown"])[0] if src.get("display_names") else "Unknown"
                    description = src.get("file_description", "")

                    # Check if it's likely a PPA
                    desc_lower = description.lower() if description else ""
                    is_ppa = any(k in desc_lower for k in ["power purchase", "ppa", "generation agreement", "wholesale power"])

                    if is_ppa or "power" in desc_lower:
                        ppa = {
                            "source": "SEC EDGAR",
                            "company": company,
                            "title": description[:100] if description else f"{company} Filing",
                            "form_type": src.get("form", ""),
                            "filing_date": src.get("file_date", ""),
                            "cik": src.get("ciks", [""])[0] if src.get("ciks") else "",
                            "accession": src.get("adsh", ""),
                            "country": "United States",
                        }

                        # Construct URL
                        if ppa["cik"] and ppa["accession"]:
                            cik = ppa["cik"].lstrip("0")
                            accession = ppa["accession"].replace("-", "")
                            ppa["url"] = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession}"

                        ppas.append(ppa)
                        print(f"    Found: {company[:30]} - {description[:40]}...")

            else:
                print(f"  Status: {response.status_code}")

        except Exception as e:
            print(f"  Error: {e}")

        time.sleep(1.5)

    # Deduplicate
    seen = set()
    unique = []
    for p in ppas:
        key = (p.get("company"), p.get("accession"))
        if key not in seen:
            seen.add(key)
            unique.append(p)

    print(f"\nTotal unique results: {len(unique)}")
    client.close()
    return unique


def fetch_filing_exhibits(ppas: list, max_fetch: int = 30):
    """Fetch and analyze exhibit documents from SEC filings."""
    print("\n" + "="*60)
    print("FETCHING FILING EXHIBITS")
    print("="*60)

    client = httpx.Client(
        timeout=30.0,
        headers={"User-Agent": "PPA-Research academic@research.edu"}
    )

    detailed_ppas = []
    fetched = 0

    for ppa in ppas:
        if fetched >= max_fetch:
            break

        url = ppa.get("url")
        if not url:
            continue

        company = ppa.get("company", "Unknown")
        print(f"\n[{fetched+1}] {company[:30]} - {ppa.get('form_type')}")

        try:
            # Fetch filing index
            index_url = f"{url}-index.htm"
            response = client.get(index_url)

            if response.status_code == 200:
                soup = BeautifulSoup(response.text, "lxml")

                # Look for exhibit documents
                for row in soup.select("table tr"):
                    cells = row.find_all("td")
                    if len(cells) >= 4:
                        doc_link = cells[2].find("a") if len(cells) > 2 else None
                        description = cells[1].get_text(strip=True) if len(cells) > 1 else ""
                        doc_type = cells[3].get_text(strip=True) if len(cells) > 3 else ""

                        desc_lower = description.lower()

                        # Check for PPA-related exhibits
                        ppa_keywords = [
                            "power purchase", "ppa", "generation agreement",
                            "wholesale power", "electricity purchase", "power supply",
                            "energy agreement", "tolling"
                        ]

                        if doc_link and any(k in desc_lower for k in ppa_keywords):
                            href = doc_link.get("href", "")
                            if href:
                                doc_url = f"https://www.sec.gov{href}" if not href.startswith("http") else href

                                # Fetch the document
                                try:
                                    doc_response = client.get(doc_url)
                                    if doc_response.status_code == 200:
                                        content = doc_response.text[:80000]
                                        metadata = extract_metadata(content)

                                        detailed_ppa = {
                                            **ppa,
                                            "exhibit_url": doc_url,
                                            "exhibit_description": description[:100],
                                            "document_type": "PPA",
                                            **metadata,
                                        }
                                        detailed_ppas.append(detailed_ppa)

                                        # Save document
                                        safe_name = re.sub(r'[^\w]', '_', f"{company[:20]}_{doc_type}")
                                        filename = f"data/raw/sec_deep/{safe_name}.html"
                                        with open(filename, "w") as f:
                                            f.write(content[:100000])
                                        detailed_ppa["local_file"] = filename

                                        print(f"    ✓ PPA: {description[:50]}...")
                                        print(f"      Capacity: {metadata.get('capacity_mw', 'N/A')} MW")
                                        print(f"      Fuel: {metadata.get('fuel_type', 'N/A')}")
                                        fetched += 1

                                except Exception as e:
                                    pass

                                time.sleep(0.3)

        except Exception as e:
            print(f"    Error: {e}")

        time.sleep(0.5)

    print(f"\nDetailed PPAs retrieved: {len(detailed_ppas)}")
    client.close()
    return detailed_ppas


def generate_report(ppas: list):
    """Generate comprehensive report."""
    print("\n" + "="*60)
    print("SEC EDGAR PPA COLLECTION REPORT")
    print("="*60)

    if not ppas:
        print("No PPAs found.")
        return

    # Statistics
    total = len(ppas)
    by_company = {}
    by_fuel = {}
    by_form = {}
    with_capacity = []
    coal_ppas = []

    for ppa in ppas:
        company = ppa.get("company", "Unknown")
        by_company[company] = by_company.get(company, 0) + 1

        fuel = ppa.get("fuel_type")
        if fuel:
            by_fuel[fuel] = by_fuel.get(fuel, 0) + 1
            if fuel == "coal":
                coal_ppas.append(ppa)

        form = ppa.get("form_type", "Unknown")
        by_form[form] = by_form.get(form, 0) + 1

        capacity = ppa.get("capacity_mw")
        if capacity:
            with_capacity.append(capacity)

    print(f"\nTotal PPAs Found: {total}")
    print(f"Coal-Related: {len(coal_ppas)}")
    print(f"With Capacity Data: {len(with_capacity)}")

    if with_capacity:
        print(f"Total Capacity: {sum(with_capacity):,.0f} MW")
        print(f"Average: {sum(with_capacity)/len(with_capacity):,.0f} MW")

    print(f"\n--- By Company ---")
    for company, count in sorted(by_company.items(), key=lambda x: x[1], reverse=True)[:15]:
        print(f"  {company}: {count}")

    print(f"\n--- By Form Type ---")
    for form, count in sorted(by_form.items(), key=lambda x: x[1], reverse=True):
        print(f"  {form}: {count}")

    if by_fuel:
        print(f"\n--- By Fuel Type ---")
        for fuel, count in sorted(by_fuel.items(), key=lambda x: x[1], reverse=True):
            print(f"  {fuel}: {count}")

    # Detailed listing
    print(f"\n--- Detailed Listing ---")
    for i, ppa in enumerate(ppas, 1):
        print(f"\n[{i}] {ppa.get('company', 'Unknown')[:40]}")
        if ppa.get("exhibit_description"):
            print(f"    Exhibit: {ppa.get('exhibit_description')[:60]}")
        print(f"    Form: {ppa.get('form_type')} | Date: {ppa.get('filing_date')}")
        print(f"    Capacity: {ppa.get('capacity_mw', 'N/A')} MW | Fuel: {ppa.get('fuel_type', 'N/A')}")
        print(f"    State: {ppa.get('state', 'N/A')}")

    # Save
    report_data = {
        "generated_at": datetime.now().isoformat(),
        "total": total,
        "coal_count": len(coal_ppas),
        "total_capacity_mw": sum(with_capacity) if with_capacity else 0,
        "by_company": by_company,
        "by_fuel": by_fuel,
        "ppas": ppas,
    }

    with open("data/reports/sec_deep_search.json", "w") as f:
        json.dump(report_data, f, indent=2, default=str)

    print(f"\n\nReport saved to: data/reports/sec_deep_search.json")


def main():
    print("="*60)
    print("DEEP SEC EDGAR PPA SEARCH")
    print(f"Started: {datetime.now().isoformat()}")
    print("="*60)

    # Search full-text
    search_results = search_sec_efts()

    # Fetch and analyze exhibits
    if search_results:
        detailed = fetch_filing_exhibits(search_results, max_fetch=40)

        # Also add search results without exhibits
        all_ppas = detailed.copy()
        for sr in search_results:
            if not any(d.get("accession") == sr.get("accession") for d in detailed):
                all_ppas.append(sr)

        generate_report(all_ppas)

    print("\nDone!")


if __name__ == "__main__":
    main()
