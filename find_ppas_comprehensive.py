#!/usr/bin/env python3
"""
Comprehensive PPA Finder - Multiple Sources
Searches SEC EDGAR, World Bank, PPIAF, and other sources.
"""

import json
import re
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, quote_plus

import httpx
from bs4 import BeautifulSoup

# Create directories
for d in ["data/raw", "data/metadata", "data/reports"]:
    Path(d).mkdir(parents=True, exist_ok=True)

ALL_PPAS = []


def get_client():
    return httpx.Client(
        timeout=45.0,
        follow_redirects=True,
        headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
    )


def extract_metadata(text: str) -> dict:
    """Extract PPA metadata from text content."""
    meta = {
        "capacity_mw": None,
        "term_years": None,
        "fuel_type": None,
        "state": None,
        "country": None,
        "price_per_mwh": None,
        "parties": [],
    }

    text_lower = text.lower()

    # Capacity
    patterns = [
        r'(\d{1,5}(?:,\d{3})*(?:\.\d+)?)\s*(?:MW|megawatts?)',
        r'(?:capacity|output)[:\s]+(\d{1,5}(?:,\d{3})*)\s*(?:MW)?',
    ]
    for p in patterns:
        m = re.search(p, text, re.I)
        if m:
            try:
                meta["capacity_mw"] = float(m.group(1).replace(",", ""))
                break
            except:
                pass

    # Term
    patterns = [
        r'(?:initial\s+)?term[:\s]+(\d+)\s*years?',
        r'(\d+)[\s-]year\s+(?:initial\s+)?term',
    ]
    for p in patterns:
        m = re.search(p, text, re.I)
        if m:
            try:
                meta["term_years"] = int(m.group(1))
                break
            except:
                pass

    # Fuel type
    if any(k in text_lower for k in ["coal", "coal-fired", "lignite", "bituminous"]):
        meta["fuel_type"] = "coal"
    elif any(k in text_lower for k in ["natural gas", "gas-fired", "ccgt", "combined cycle"]):
        meta["fuel_type"] = "natural_gas"
    elif any(k in text_lower for k in ["nuclear"]):
        meta["fuel_type"] = "nuclear"
    elif any(k in text_lower for k in ["hydro"]):
        meta["fuel_type"] = "hydro"
    elif any(k in text_lower for k in ["solar", "photovoltaic"]):
        meta["fuel_type"] = "solar"
    elif any(k in text_lower for k in ["wind"]):
        meta["fuel_type"] = "wind"

    # Countries
    countries = {
        "United States": ["united states", "u.s.", "usa"],
        "Vietnam": ["vietnam", "vietnamese"],
        "India": ["india", "indian"],
        "Indonesia": ["indonesia", "indonesian"],
        "China": ["china", "chinese"],
        "South Africa": ["south africa"],
        "Philippines": ["philippines", "philippine"],
        "Pakistan": ["pakistan"],
        "Bangladesh": ["bangladesh"],
        "Thailand": ["thailand"],
        "Malaysia": ["malaysia"],
    }
    for country, keywords in countries.items():
        if any(k in text_lower for k in keywords):
            meta["country"] = country
            break

    # US States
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
        if state.lower() in text_lower:
            meta["state"] = state
            meta["country"] = "United States"
            break

    return meta


def search_sec_fulltext():
    """Search SEC EDGAR full-text for PPAs."""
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

    results = []

    # EDGAR full-text search endpoint
    search_url = "https://efts.sec.gov/LATEST/search-index"

    queries = [
        '"power purchase agreement"',
        '"PPA" "coal"',
        '"generation agreement"',
        '"wholesale power agreement"',
    ]

    for query in queries:
        print(f"\nSearching: {query}")

        try:
            payload = {
                "q": query,
                "dateRange": "custom",
                "startdt": "2015-01-01",
                "enddt": "2025-12-31",
                "forms": ["10-K", "8-K", "10-Q"],
            }

            response = client.post(search_url, json=payload)
            print(f"  Status: {response.status_code}")

            if response.status_code == 200:
                try:
                    data = response.json()
                    total = data.get("hits", {}).get("total", {})
                    if isinstance(total, dict):
                        total = total.get("value", 0)
                    print(f"  Hits: {total}")

                    hits = data.get("hits", {}).get("hits", [])
                    for hit in hits[:15]:
                        src = hit.get("_source", {})
                        results.append({
                            "source": "SEC EDGAR",
                            "company": src.get("display_names", ["Unknown"])[0] if src.get("display_names") else "Unknown",
                            "form": src.get("form", ""),
                            "date": src.get("file_date", ""),
                            "description": src.get("file_description", "")[:200] if src.get("file_description") else "",
                            "cik": src.get("ciks", [""])[0] if src.get("ciks") else "",
                            "accession": src.get("adsh", ""),
                        })
                except Exception as e:
                    print(f"  Parse error: {e}")

        except Exception as e:
            print(f"  Error: {e}")

        time.sleep(1)

    # Deduplicate
    seen = set()
    unique = []
    for r in results:
        key = (r.get("company"), r.get("accession"))
        if key not in seen:
            seen.add(key)
            unique.append(r)

    print(f"\nUnique SEC results: {len(unique)}")
    client.close()
    return unique


def search_world_bank():
    """Search World Bank for PPAs."""
    print("\n" + "="*60)
    print("WORLD BANK / PPIAF PPA SEARCH")
    print("="*60)

    client = get_client()
    results = []

    # Known PPA document pages
    ppa_sources = [
        {
            "url": "https://ppp.worldbank.org/public-private-partnership/library/power-purchase-agreement-ppa-example-1",
            "title": "Vietnam Coal-Fired Power Plant PPA",
            "country": "Vietnam",
            "description": "BOT Power Purchase Agreement for coal-fired power plant",
        },
        {
            "url": "https://ppiaf.org/documents/1824",
            "title": "Power Purchase Agreement Example (PPIAF)",
            "country": "International",
            "description": "PPIAF sample PPA document",
        },
        {
            "url": "https://ppp.worldbank.org/sector/energy/energy-power-agreements/power-purchase-agreements",
            "title": "World Bank Energy PPAs Overview",
            "country": "International",
            "description": "Collection of PPA resources",
        },
    ]

    for source in ppa_sources:
        print(f"\nFetching: {source['title'][:50]}...")

        try:
            response = client.get(source["url"])
            print(f"  Status: {response.status_code}")

            if response.status_code == 200:
                soup = BeautifulSoup(response.text, "lxml")

                # Find PDF links
                for link in soup.select("a[href*='.pdf'], a.file-download"):
                    href = link.get("href", "")
                    text = link.get_text(strip=True)

                    if href:
                        if not href.startswith("http"):
                            href = urljoin(source["url"], href)

                        results.append({
                            "source": "World Bank/PPIAF",
                            "title": text or source["title"],
                            "url": href,
                            "country": source["country"],
                            "document_type": "PPA Template",
                            "file_type": "pdf",
                        })
                        print(f"    PDF: {text[:40] if text else 'Document'}...")

                # Also add the page itself if it's a PPA document
                results.append({
                    "source": "World Bank/PPIAF",
                    "title": source["title"],
                    "url": source["url"],
                    "country": source["country"],
                    "description": source["description"],
                })

        except Exception as e:
            print(f"  Error: {e}")

        time.sleep(1)

    print(f"\nWorld Bank results: {len(results)}")
    client.close()
    return results


def search_regulatory_databases():
    """Search regulatory databases for PPAs."""
    print("\n" + "="*60)
    print("REGULATORY DATABASE SEARCH")
    print("="*60)

    client = get_client()
    results = []

    # India CERC
    print("\n--- India CERC (Central Electricity Regulatory Commission) ---")
    try:
        cerc_url = "https://cercind.gov.in/Rop11.html"  # Thermal tariff orders
        response = client.get(cerc_url)
        print(f"  Status: {response.status_code}")

        if response.status_code == 200:
            soup = BeautifulSoup(response.text, "lxml")

            for link in soup.select("a[href*='.pdf']"):
                href = link.get("href", "")
                text = link.get_text(strip=True)

                if href and any(k in text.lower() for k in ["tariff", "ppa", "agreement", "order"]):
                    if not href.startswith("http"):
                        href = f"https://cercind.gov.in/{href}"

                    results.append({
                        "source": "India CERC",
                        "title": text[:100],
                        "url": href,
                        "country": "India",
                        "document_type": "Tariff Order",
                    })
                    print(f"    Found: {text[:50]}...")

    except Exception as e:
        print(f"  Error: {e}")

    time.sleep(2)

    # South Africa NERSA
    print("\n--- South Africa NERSA ---")
    try:
        nersa_url = "https://www.nersa.org.za"
        response = client.get(nersa_url)
        print(f"  Status: {response.status_code}")

        if response.status_code == 200:
            soup = BeautifulSoup(response.text, "lxml")

            for link in soup.select("a"):
                href = link.get("href", "")
                text = link.get_text(strip=True).lower()

                if any(k in text for k in ["ipp", "ppa", "electricity", "tariff", "generation"]):
                    if href and not href.startswith("http"):
                        href = urljoin(nersa_url, href)

                    if href and len(text) > 10:
                        results.append({
                            "source": "South Africa NERSA",
                            "title": link.get_text(strip=True)[:100],
                            "url": href,
                            "country": "South Africa",
                        })

    except Exception as e:
        print(f"  Error: {e}")

    print(f"\nRegulatory results: {len(results)}")
    client.close()
    return results


def search_academic_sources():
    """Search academic/research sources for PPA documents."""
    print("\n" + "="*60)
    print("ACADEMIC/RESEARCH SOURCES")
    print("="*60)

    client = get_client()
    results = []

    # ResourceContracts.org
    print("\n--- ResourceContracts.org ---")
    try:
        rc_url = "https://resourcecontracts.org/search?q=power+purchase+agreement"
        response = client.get(rc_url)
        print(f"  Status: {response.status_code}")

        if response.status_code == 200:
            soup = BeautifulSoup(response.text, "lxml")

            for item in soup.select(".contract-item, .search-result, article"):
                link = item.select_one("a")
                if link:
                    href = link.get("href", "")
                    text = link.get_text(strip=True)

                    if href and len(text) > 10:
                        results.append({
                            "source": "ResourceContracts.org",
                            "title": text[:100],
                            "url": href if href.startswith("http") else f"https://resourcecontracts.org{href}",
                        })
                        print(f"    Found: {text[:50]}...")

    except Exception as e:
        print(f"  Error: {e}")

    print(f"\nAcademic results: {len(results)}")
    client.close()
    return results


def fetch_known_ppa_documents():
    """Fetch known PPA documents from reliable sources."""
    print("\n" + "="*60)
    print("FETCHING KNOWN PPA DOCUMENTS")
    print("="*60)

    client = get_client()
    ppas = []

    # Direct links to known PPA documents
    known_ppas = [
        {
            "title": "Pacificorp Power Purchase Agreement (>1000kW)",
            "url": "https://www.sec.gov/Archives/edgar/data/783325/000119312507041253/dex1046b.htm",
            "source": "SEC EDGAR",
            "country": "United States",
            "company": "Pacificorp",
        },
        {
            "title": "AEP Power Supply Agreement",
            "url": "https://www.sec.gov/Archives/edgar/data/49816/000119312510043155/dex102.htm",
            "source": "SEC EDGAR",
            "country": "United States",
            "company": "AEP",
        },
        {
            "title": "Master Power Purchase and Sale Agreement",
            "url": "https://www.sec.gov/Archives/edgar/data/31978/000119312505099245/dex1003.htm",
            "source": "SEC EDGAR",
            "country": "United States",
            "company": "Dominion",
        },
        {
            "title": "Vietnam Coal-Fired Power Plant BOT PPA",
            "url": "https://ppp.worldbank.org/sites/default/files/documents/Vietnam%20Phu%20My%203%20Power%20Project%20Power%20Purchase%20Agreement.pdf",
            "source": "World Bank",
            "country": "Vietnam",
            "fuel_type": "coal",
        },
    ]

    for ppa in known_ppas:
        print(f"\nFetching: {ppa['title'][:50]}...")

        try:
            response = client.get(ppa["url"])
            print(f"  Status: {response.status_code}")

            if response.status_code == 200:
                content = response.text[:100000] if response.headers.get("content-type", "").startswith("text") else ""

                # Extract metadata
                metadata = extract_metadata(content)

                ppa_record = {
                    **ppa,
                    **metadata,
                    "content_length": len(response.content),
                    "fetched": True,
                }

                # Override with known data
                if "country" in ppa:
                    ppa_record["country"] = ppa["country"]
                if "fuel_type" in ppa:
                    ppa_record["fuel_type"] = ppa["fuel_type"]

                ppas.append(ppa_record)

                print(f"    Capacity: {metadata.get('capacity_mw', 'N/A')} MW")
                print(f"    Term: {metadata.get('term_years', 'N/A')} years")
                print(f"    Fuel: {ppa_record.get('fuel_type', 'N/A')}")
                print(f"    Country: {ppa_record.get('country', 'N/A')}")

                # Save document
                safe_title = re.sub(r'[^\w\-]', '_', ppa["title"][:40])
                filename = f"data/raw/{safe_title}.html"
                with open(filename, "wb") as f:
                    f.write(response.content)
                ppa_record["local_file"] = filename

        except Exception as e:
            print(f"  Error: {e}")

        time.sleep(1)

    print(f"\nKnown PPAs fetched: {len(ppas)}")
    client.close()
    return ppas


def search_sec_exhibits_html():
    """Search SEC for exhibits by parsing HTML filing pages."""
    print("\n" + "="*60)
    print("SEC EDGAR EXHIBIT SEARCH (HTML)")
    print("="*60)

    client = httpx.Client(
        timeout=30.0,
        follow_redirects=True,
        headers={
            "User-Agent": "PPA-Research academic@research.edu",
        }
    )

    results = []

    # Major utilities to search
    companies = [
        ("Duke Energy", "1326160"),
        ("Southern Company", "92122"),
        ("American Electric Power", "4904"),
        ("Dominion Energy", "715957"),
        ("Xcel Energy", "72903"),
    ]

    for company_name, cik in companies:
        print(f"\n--- {company_name} ---")

        # Get company filings page
        filings_url = f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=10-K&dateb=&owner=include&count=10"

        try:
            response = client.get(filings_url)

            if response.status_code == 200:
                soup = BeautifulSoup(response.text, "lxml")

                # Find filing links
                for row in soup.select("table.tableFile2 tr"):
                    cells = row.find_all("td")
                    if len(cells) >= 4:
                        form_type = cells[0].get_text(strip=True)
                        if form_type == "10-K":
                            doc_link = cells[1].find("a")
                            date = cells[3].get_text(strip=True)

                            if doc_link:
                                doc_url = doc_link.get("href", "")
                                if doc_url and not doc_url.startswith("http"):
                                    doc_url = f"https://www.sec.gov{doc_url}"

                                print(f"  10-K from {date}")

                                # Get filing detail page
                                try:
                                    detail_resp = client.get(doc_url)
                                    if detail_resp.status_code == 200:
                                        detail_soup = BeautifulSoup(detail_resp.text, "lxml")

                                        # Find exhibits
                                        for ex_row in detail_soup.select("table.tableFile tr"):
                                            ex_cells = ex_row.find_all("td")
                                            if len(ex_cells) >= 4:
                                                ex_type = ex_cells[3].get_text(strip=True).lower()
                                                ex_desc = ex_cells[1].get_text(strip=True).lower()
                                                ex_link = ex_cells[2].find("a")

                                                # Check for PPA-related exhibits
                                                ppa_keywords = ["power purchase", "ppa", "generation agreement",
                                                              "wholesale power", "electricity purchase"]

                                                if any(k in ex_desc for k in ppa_keywords):
                                                    if ex_link:
                                                        ex_url = ex_link.get("href", "")
                                                        if ex_url and not ex_url.startswith("http"):
                                                            ex_url = f"https://www.sec.gov{ex_url}"

                                                        results.append({
                                                            "source": "SEC EDGAR",
                                                            "company": company_name,
                                                            "title": ex_cells[1].get_text(strip=True)[:100],
                                                            "url": ex_url,
                                                            "filing_date": date,
                                                            "country": "United States",
                                                        })
                                                        print(f"    ✓ PPA: {ex_cells[1].get_text(strip=True)[:50]}...")

                                except Exception as e:
                                    pass

                                time.sleep(0.5)

        except Exception as e:
            print(f"  Error: {e}")

        time.sleep(1)

    print(f"\nSEC exhibit results: {len(results)}")
    client.close()
    return results


def generate_comprehensive_report(all_ppas: list):
    """Generate comprehensive report of all found PPAs."""
    print("\n" + "="*60)
    print("COMPREHENSIVE PPA REPORT")
    print("="*60)

    if not all_ppas:
        print("No PPAs found.")
        return

    total = len(all_ppas)

    # Statistics
    by_source = {}
    by_country = {}
    by_fuel = {}
    coal_ppas = []
    with_capacity = []
    with_term = []

    for ppa in all_ppas:
        # By source
        source = ppa.get("source", "Unknown")
        by_source[source] = by_source.get(source, 0) + 1

        # By country
        country = ppa.get("country", "Unknown")
        if country:
            by_country[country] = by_country.get(country, 0) + 1

        # By fuel
        fuel = ppa.get("fuel_type")
        if fuel:
            by_fuel[fuel] = by_fuel.get(fuel, 0) + 1
            if fuel == "coal":
                coal_ppas.append(ppa)

        # Capacity
        capacity = ppa.get("capacity_mw")
        if capacity:
            with_capacity.append(capacity)

        # Term
        term = ppa.get("term_years")
        if term:
            with_term.append(term)

    print(f"\n{'='*40}")
    print(f"SUMMARY STATISTICS")
    print(f"{'='*40}")
    print(f"Total PPAs Found: {total}")

    print(f"\n--- By Source ---")
    for source, count in sorted(by_source.items(), key=lambda x: x[1], reverse=True):
        print(f"  {source}: {count}")

    print(f"\n--- By Country ---")
    for country, count in sorted(by_country.items(), key=lambda x: x[1], reverse=True):
        print(f"  {country}: {count}")

    if by_fuel:
        print(f"\n--- By Fuel Type ---")
        for fuel, count in sorted(by_fuel.items(), key=lambda x: x[1], reverse=True):
            print(f"  {fuel}: {count}")

    if with_capacity:
        print(f"\n--- Capacity Statistics ---")
        print(f"  PPAs with capacity data: {len(with_capacity)}")
        print(f"  Total capacity: {sum(with_capacity):,.0f} MW")
        print(f"  Average capacity: {sum(with_capacity)/len(with_capacity):,.0f} MW")
        print(f"  Max single PPA: {max(with_capacity):,.0f} MW")

    if with_term:
        print(f"\n--- Contract Terms ---")
        print(f"  PPAs with term data: {len(with_term)}")
        print(f"  Average term: {sum(with_term)/len(with_term):.1f} years")

    # Detailed listing
    print(f"\n{'='*40}")
    print(f"DETAILED PPA LISTING")
    print(f"{'='*40}")

    for i, ppa in enumerate(all_ppas, 1):
        print(f"\n[{i}] {ppa.get('title', 'Unknown')[:70]}")
        print(f"    Source: {ppa.get('source', 'N/A')}")
        print(f"    Company: {ppa.get('company', 'N/A')}")
        print(f"    Country: {ppa.get('country', 'N/A')}")
        print(f"    State: {ppa.get('state', 'N/A')}")
        print(f"    Fuel Type: {ppa.get('fuel_type', 'N/A')}")
        print(f"    Capacity: {ppa.get('capacity_mw', 'N/A')} MW")
        print(f"    Term: {ppa.get('term_years', 'N/A')} years")
        print(f"    Date: {ppa.get('filing_date', ppa.get('date', 'N/A'))}")
        print(f"    URL: {ppa.get('url', 'N/A')[:70]}...")

    # Save report
    report = {
        "generated_at": datetime.now().isoformat(),
        "total_ppas": total,
        "statistics": {
            "by_source": by_source,
            "by_country": by_country,
            "by_fuel_type": by_fuel,
            "total_capacity_mw": sum(with_capacity) if with_capacity else 0,
            "average_term_years": sum(with_term)/len(with_term) if with_term else 0,
        },
        "ppas": all_ppas,
    }

    report_file = "data/reports/comprehensive_ppa_report.json"
    with open(report_file, "w") as f:
        json.dump(report, f, indent=2, default=str)

    # Also save CSV
    csv_file = "data/reports/ppas_found.csv"
    with open(csv_file, "w") as f:
        headers = ["ID", "Title", "Source", "Company", "Country", "State", "Fuel Type", "Capacity (MW)", "Term (Years)", "URL"]
        f.write(",".join(headers) + "\n")

        for i, ppa in enumerate(all_ppas, 1):
            row = [
                str(i),
                f'"{ppa.get("title", "")[:50]}"',
                ppa.get("source", ""),
                ppa.get("company", ""),
                ppa.get("country", ""),
                ppa.get("state", ""),
                ppa.get("fuel_type", ""),
                str(ppa.get("capacity_mw", "")),
                str(ppa.get("term_years", "")),
                ppa.get("url", "")[:100],
            ]
            f.write(",".join(row) + "\n")

    print(f"\n\nReports saved to:")
    print(f"  - {report_file}")
    print(f"  - {csv_file}")


def main():
    print("="*60)
    print("COMPREHENSIVE PPA FINDER")
    print(f"Started: {datetime.now().isoformat()}")
    print("="*60)

    all_ppas = []

    # 1. Fetch known PPA documents
    known_ppas = fetch_known_ppa_documents()
    all_ppas.extend(known_ppas)

    # 2. Search SEC EDGAR exhibits via HTML
    sec_exhibits = search_sec_exhibits_html()
    all_ppas.extend(sec_exhibits)

    # 3. Search World Bank
    wb_results = search_world_bank()
    all_ppas.extend(wb_results)

    # 4. Search regulatory databases
    reg_results = search_regulatory_databases()
    all_ppas.extend(reg_results)

    # 5. Academic sources
    academic = search_academic_sources()
    all_ppas.extend(academic)

    # Deduplicate by URL
    seen_urls = set()
    unique_ppas = []
    for ppa in all_ppas:
        url = ppa.get("url", "")
        if url and url not in seen_urls:
            seen_urls.add(url)
            unique_ppas.append(ppa)

    # Generate report
    generate_comprehensive_report(unique_ppas)

    print("\n" + "="*60)
    print("COLLECTION COMPLETE")
    print("="*60)


if __name__ == "__main__":
    main()
