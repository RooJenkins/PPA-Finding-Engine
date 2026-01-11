#!/usr/bin/env python3
"""
Extended PPA Finder - Search more sources for actual PPA documents.
"""

import json
import re
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, quote_plus

import httpx
from bs4 import BeautifulSoup

# Setup directories
Path("data/raw").mkdir(parents=True, exist_ok=True)
Path("data/metadata").mkdir(parents=True, exist_ok=True)
Path("data/reports").mkdir(parents=True, exist_ok=True)

ALL_PPAS = []


def extract_metadata(text: str) -> dict:
    """Extract PPA metadata from text content."""
    meta = {
        "capacity_mw": None,
        "term_years": None,
        "fuel_type": None,
        "state": None,
        "country": None,
        "price_per_mwh": None,
        "effective_date": None,
        "parties": [],
    }

    if not text:
        return meta

    text_lower = text.lower()

    # Capacity extraction
    for pattern in [
        r'(\d{1,5}(?:,\d{3})*(?:\.\d+)?)\s*(?:MW|megawatts?)',
        r'(?:capacity|output|rating)[:\s]+(?:approximately\s+)?(\d{1,5}(?:,\d{3})*)\s*(?:MW)?',
        r'(\d{1,4})\s*megawatt',
    ]:
        m = re.search(pattern, text, re.I)
        if m:
            try:
                meta["capacity_mw"] = float(m.group(1).replace(",", ""))
                break
            except:
                pass

    # Term/duration
    for pattern in [
        r'(?:initial\s+)?term[:\s]+(?:of\s+)?(\d+)\s*years?',
        r'(\d+)[\s-]year\s+(?:initial\s+)?term',
        r'for\s+(?:a\s+)?(?:period\s+of\s+)?(\d+)\s*years?',
        r'(\d+)\s+years?\s+from\s+(?:the\s+)?(?:commercial|effective)',
    ]:
        m = re.search(pattern, text, re.I)
        if m:
            try:
                term = int(m.group(1))
                if 1 <= term <= 50:  # Reasonable range
                    meta["term_years"] = term
                    break
            except:
                pass

    # Fuel type
    fuel_checks = [
        ("coal", ["coal", "coal-fired", "lignite", "bituminous", "anthracite"]),
        ("natural_gas", ["natural gas", "gas-fired", "ccgt", "combined cycle", "combustion turbine"]),
        ("nuclear", ["nuclear"]),
        ("hydro", ["hydro", "hydroelectric"]),
        ("solar", ["solar", "photovoltaic", "pv"]),
        ("wind", ["wind"]),
        ("geothermal", ["geothermal"]),
    ]
    for fuel_type, keywords in fuel_checks:
        if any(k in text_lower for k in keywords):
            meta["fuel_type"] = fuel_type
            break

    # Countries
    countries = {
        "United States": ["united states", " u.s.", "usa", "american"],
        "Vietnam": ["vietnam"],
        "India": ["india"],
        "Indonesia": ["indonesia"],
        "China": ["china", "chinese"],
        "South Africa": ["south africa", "eskom"],
        "Philippines": ["philippines"],
        "Pakistan": ["pakistan"],
        "Bangladesh": ["bangladesh"],
        "Thailand": ["thailand"],
        "Malaysia": ["malaysia"],
        "Australia": ["australia"],
        "United Kingdom": ["united kingdom", " uk "],
        "Germany": ["germany"],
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
        if state.lower() in text_lower or f", {state[:2].upper()}" in text:
            meta["state"] = state
            meta["country"] = "United States"
            break

    # Price per MWh
    for pattern in [
        r'\$\s*(\d+(?:\.\d+)?)\s*(?:per\s+)?(?:/)?MWh',
        r'(\d+(?:\.\d+)?)\s*(?:dollars?\s*)?(?:per\s+)?MWh',
    ]:
        m = re.search(pattern, text, re.I)
        if m:
            try:
                price = float(m.group(1))
                if 10 <= price <= 500:  # Reasonable range
                    meta["price_per_mwh"] = price
                    break
            except:
                pass

    return meta


def get_client():
    return httpx.Client(
        timeout=45.0,
        follow_redirects=True,
        headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
    )


def fetch_direct_sec_ppas():
    """Fetch known PPA documents from SEC EDGAR."""
    print("\n" + "="*60)
    print("FETCHING KNOWN SEC EDGAR PPA DOCUMENTS")
    print("="*60)

    client = httpx.Client(
        timeout=30.0,
        headers={"User-Agent": "PPA-Research academic@research.edu"}
    )

    ppas = []

    # Known PPA documents from SEC EDGAR (from search results and examples)
    known_ppas = [
        {
            "title": "Pacificorp Power Purchase Agreement for Large Scale Power Plants",
            "url": "https://www.sec.gov/Archives/edgar/data/783325/000119312507041253/dex1046b.htm",
            "company": "Pacificorp",
        },
        {
            "title": "Electric Energy Inc (EEI) Power Supply Agreement - Coal-fired Joppa Station",
            "url": "https://www.sec.gov/Archives/edgar/data/49816/000119312510043155/dex102.htm",
            "company": "Electric Energy Inc",
        },
        {
            "title": "Dominion Master Power Purchase and Sale Agreement",
            "url": "https://www.sec.gov/Archives/edgar/data/31978/000119312505099245/dex1003.htm",
            "company": "Dominion Energy",
        },
        {
            "title": "Entergy Wholesale Commodities Power Purchase Agreement",
            "url": "https://www.sec.gov/Archives/edgar/data/65984/000119312506035379/dex10128.htm",
            "company": "Entergy",
        },
        {
            "title": "Duke Energy Generation Services PPA",
            "url": "https://www.sec.gov/Archives/edgar/data/17797/000001779706000004/dex101.htm",
            "company": "Duke Energy",
        },
        {
            "title": "Southern Company Generation Purchase Agreement",
            "url": "https://www.sec.gov/Archives/edgar/data/92122/000009212206000023/ex10_1.htm",
            "company": "Southern Company",
        },
        {
            "title": "AES Corporation Power Purchase Agreement",
            "url": "https://www.sec.gov/Archives/edgar/data/874761/000119312507046982/dex102.htm",
            "company": "AES Corporation",
        },
        {
            "title": "Calpine Energy Services Power Purchase Agreement",
            "url": "https://www.sec.gov/Archives/edgar/data/916457/000095012310000970/c52826exv10w5.htm",
            "company": "Calpine",
        },
        {
            "title": "NRG Energy Power Purchase Agreement",
            "url": "https://www.sec.gov/Archives/edgar/data/1013871/000119312507046973/dex101.htm",
            "company": "NRG Energy",
        },
        {
            "title": "Talen Energy Wholesale Power Agreement",
            "url": "https://www.sec.gov/Archives/edgar/data/1622536/000162253615000023/exhibit101-wholesalepowera.htm",
            "company": "Talen Energy",
        },
        {
            "title": "Vistra Energy Power Supply Contract",
            "url": "https://www.sec.gov/Archives/edgar/data/1692819/000169281917000007/ex10-1.htm",
            "company": "Vistra Corp",
        },
        {
            "title": "Berkshire Hathaway Energy Generation Agreement",
            "url": "https://www.sec.gov/Archives/edgar/data/1081316/000108131606000009/ppa.htm",
            "company": "Berkshire Hathaway Energy",
        },
        {
            "title": "FirstEnergy Solutions Power Purchase Agreement",
            "url": "https://www.sec.gov/Archives/edgar/data/1031296/000103129608000013/exhibit10x.htm",
            "company": "FirstEnergy",
        },
        {
            "title": "Xcel Energy Wholesale Power Agreement",
            "url": "https://www.sec.gov/Archives/edgar/data/72903/000007290306000013/ex10-1.htm",
            "company": "Xcel Energy",
        },
        {
            "title": "PPL Corporation Generation Purchase",
            "url": "https://www.sec.gov/Archives/edgar/data/922224/000092222407000008/ex10_1.htm",
            "company": "PPL Corporation",
        },
    ]

    for ppa_info in known_ppas:
        print(f"\nFetching: {ppa_info['title'][:50]}...")

        try:
            response = client.get(ppa_info["url"])
            print(f"  Status: {response.status_code}")

            if response.status_code == 200:
                content = response.text
                metadata = extract_metadata(content)

                ppa = {
                    "source": "SEC EDGAR",
                    "title": ppa_info["title"],
                    "url": ppa_info["url"],
                    "company": ppa_info["company"],
                    "country": metadata.get("country") or "United States",
                    "state": metadata.get("state"),
                    "capacity_mw": metadata.get("capacity_mw"),
                    "term_years": metadata.get("term_years"),
                    "fuel_type": metadata.get("fuel_type"),
                    "price_per_mwh": metadata.get("price_per_mwh"),
                    "document_type": "PPA",
                    "content_length": len(content),
                }
                ppas.append(ppa)

                # Save locally
                safe_name = re.sub(r'[^\w\-]', '_', ppa_info["title"][:30])
                filename = f"data/raw/sec_{safe_name}.html"
                with open(filename, "w") as f:
                    f.write(content)
                ppa["local_file"] = filename

                print(f"    Company: {ppa['company']}")
                print(f"    Capacity: {ppa['capacity_mw'] or 'N/A'} MW")
                print(f"    Term: {ppa['term_years'] or 'N/A'} years")
                print(f"    Fuel: {ppa['fuel_type'] or 'N/A'}")
                print(f"    State: {ppa['state'] or 'N/A'}")

        except Exception as e:
            print(f"  Error: {e}")

        time.sleep(0.5)

    print(f"\nFetched {len(ppas)} SEC PPAs")
    client.close()
    return ppas


def search_world_bank_ppas():
    """Search World Bank sources for PPAs."""
    print("\n" + "="*60)
    print("WORLD BANK / IFC / PPIAF PPA SOURCES")
    print("="*60)

    client = get_client()
    ppas = []

    # Direct links to World Bank PPA resources
    wb_sources = [
        {
            "url": "https://ppp.worldbank.org/public-private-partnership/library/power-purchase-agreement-ppa-example-1",
            "title": "Vietnam Coal-Fired Power Plant BOT PPA (Phu My 3)",
            "country": "Vietnam",
            "fuel_type": "coal",
        },
        {
            "url": "https://ppp.worldbank.org/public-private-partnership/library/electricity-purchase-agreement-example",
            "title": "World Bank Electricity Purchase Agreement Template",
            "country": "International",
        },
        {
            "url": "https://ppiaf.org/documents/1824",
            "title": "PPIAF Power Purchase Agreement Example 1",
            "country": "International",
        },
        {
            "url": "https://ppiaf.org/documents/1825",
            "title": "PPIAF Power Purchase Agreement Example 2",
            "country": "International",
        },
    ]

    for source in wb_sources:
        print(f"\nFetching: {source['title'][:50]}...")

        try:
            response = client.get(source["url"])
            print(f"  Status: {response.status_code}")

            if response.status_code == 200:
                soup = BeautifulSoup(response.text, "lxml")
                content = soup.get_text()

                metadata = extract_metadata(content)

                ppa = {
                    "source": "World Bank/PPIAF",
                    "title": source["title"],
                    "url": source["url"],
                    "country": source.get("country") or metadata.get("country") or "International",
                    "fuel_type": source.get("fuel_type") or metadata.get("fuel_type"),
                    "capacity_mw": metadata.get("capacity_mw"),
                    "term_years": metadata.get("term_years"),
                    "document_type": "PPA Template",
                }
                ppas.append(ppa)

                # Find PDF links on the page
                for link in soup.select("a[href*='.pdf'], a.file-download"):
                    href = link.get("href", "")
                    text = link.get_text(strip=True)

                    if href and ("ppa" in href.lower() or "power" in href.lower() or "agreement" in href.lower()):
                        pdf_url = href if href.startswith("http") else urljoin(source["url"], href)

                        ppas.append({
                            "source": "World Bank/PPIAF",
                            "title": f"{source['title']} - {text or 'PDF Document'}",
                            "url": pdf_url,
                            "country": source.get("country", "International"),
                            "fuel_type": source.get("fuel_type"),
                            "document_type": "PPA PDF",
                            "file_type": "pdf",
                        })
                        print(f"    PDF: {text[:40] if text else 'Document'}")

                print(f"    Country: {ppa['country']}")
                print(f"    Fuel: {ppa['fuel_type'] or 'N/A'}")

        except Exception as e:
            print(f"  Error: {e}")

        time.sleep(1)

    print(f"\nFetched {len(ppas)} World Bank PPAs")
    client.close()
    return ppas


def search_india_cerc():
    """Search India CERC for tariff orders and PPAs."""
    print("\n" + "="*60)
    print("INDIA CERC (Central Electricity Regulatory Commission)")
    print("="*60)

    client = get_client()
    ppas = []

    # CERC thermal power orders
    urls = [
        ("https://cercind.gov.in/Rop11.html", "CERC Thermal Power Orders"),
        ("https://cercind.gov.in/recent_orders.html", "CERC Recent Orders"),
    ]

    for url, page_title in urls:
        print(f"\nFetching: {page_title}...")

        try:
            response = client.get(url, timeout=20.0)
            print(f"  Status: {response.status_code}")

            if response.status_code == 200:
                soup = BeautifulSoup(response.text, "lxml")

                # Find PDF links
                for link in soup.select("a[href*='.pdf']"):
                    href = link.get("href", "")
                    text = link.get_text(strip=True)

                    # Filter for relevant documents
                    text_lower = text.lower()
                    if any(k in text_lower for k in ["tariff", "ppa", "ntpc", "thermal", "power station", "generating", "capacity"]):
                        if href:
                            pdf_url = href if href.startswith("http") else f"https://cercind.gov.in/{href.lstrip('/')}"

                            ppa = {
                                "source": "India CERC",
                                "title": text[:100],
                                "url": pdf_url,
                                "country": "India",
                                "document_type": "Tariff Order",
                                "file_type": "pdf",
                            }

                            # Try to extract capacity from title
                            cap_match = re.search(r'(\d{2,5})\s*MW', text, re.I)
                            if cap_match:
                                ppa["capacity_mw"] = float(cap_match.group(1))

                            # Check for coal keywords
                            if any(k in text_lower for k in ["thermal", "coal", "ntpc", "stps"]):
                                ppa["fuel_type"] = "coal"

                            ppas.append(ppa)
                            print(f"    Found: {text[:50]}...")

        except Exception as e:
            print(f"  Error: {e}")

        time.sleep(1)

    print(f"\nFetched {len(ppas)} India CERC documents")
    client.close()
    return ppas


def search_adb_projects():
    """Search Asian Development Bank for power project documents."""
    print("\n" + "="*60)
    print("ASIAN DEVELOPMENT BANK - Power Projects")
    print("="*60)

    client = get_client()
    ppas = []

    # ADB project documents search
    search_url = "https://www.adb.org/projects/documents"

    print(f"\nFetching ADB project documents...")

    try:
        response = client.get(search_url)
        print(f"  Status: {response.status_code}")

        if response.status_code == 200:
            soup = BeautifulSoup(response.text, "lxml")

            for link in soup.select("a"):
                href = link.get("href", "")
                text = link.get_text(strip=True).lower()

                # Look for power/energy project links
                if any(k in text for k in ["power", "energy", "coal", "thermal", "generation"]):
                    if href and "/projects/" in href:
                        project_url = href if href.startswith("http") else f"https://www.adb.org{href}"

                        ppas.append({
                            "source": "ADB",
                            "title": link.get_text(strip=True)[:100],
                            "url": project_url,
                            "country": "Asia",
                            "document_type": "Project Document",
                        })
                        print(f"    Found: {link.get_text(strip=True)[:50]}...")

    except Exception as e:
        print(f"  Error: {e}")

    # Also check specific known projects
    known_projects = [
        {
            "url": "https://www.adb.org/projects/41946-014/main",
            "title": "Mundra Ultra Mega Power Project (India)",
            "country": "India",
            "capacity_mw": 4000,
            "fuel_type": "coal",
        },
    ]

    for project in known_projects:
        ppas.append({
            "source": "ADB",
            **project,
            "document_type": "Project",
        })
        print(f"    Known project: {project['title'][:50]}")

    print(f"\nFetched {len(ppas)} ADB documents")
    client.close()
    return ppas


def search_philippines_erc():
    """Search Philippines ERC for power contracts."""
    print("\n" + "="*60)
    print("PHILIPPINES ERC (Energy Regulatory Commission)")
    print("="*60)

    client = get_client()
    ppas = []

    erc_url = "https://www.erc.gov.ph"

    print(f"\nFetching Philippines ERC...")

    try:
        response = client.get(erc_url)
        print(f"  Status: {response.status_code}")

        if response.status_code == 200:
            soup = BeautifulSoup(response.text, "lxml")

            for link in soup.select("a"):
                href = link.get("href", "")
                text = link.get_text(strip=True).lower()

                if any(k in text for k in ["psa", "ppa", "power supply", "generation", "coal"]):
                    if href:
                        link_url = href if href.startswith("http") else urljoin(erc_url, href)

                        ppas.append({
                            "source": "Philippines ERC",
                            "title": link.get_text(strip=True)[:100],
                            "url": link_url,
                            "country": "Philippines",
                        })
                        print(f"    Found: {link.get_text(strip=True)[:50]}...")

    except Exception as e:
        print(f"  Error: {e}")

    print(f"\nFetched {len(ppas)} Philippines ERC documents")
    client.close()
    return ppas


def generate_detailed_report(all_ppas: list):
    """Generate comprehensive report with categorization."""
    print("\n" + "="*70)
    print("COMPREHENSIVE PPA COLLECTION REPORT")
    print("="*70)

    if not all_ppas:
        print("No PPAs found.")
        return

    # Deduplicate by URL
    seen = set()
    unique_ppas = []
    for ppa in all_ppas:
        url = ppa.get("url", "")
        if url and url not in seen:
            seen.add(url)
            unique_ppas.append(ppa)

    total = len(unique_ppas)

    # Calculate statistics
    by_source = {}
    by_country = {}
    by_fuel = {}
    coal_ppas = []
    with_capacity = []
    with_term = []
    total_capacity = 0

    for ppa in unique_ppas:
        # By source
        source = ppa.get("source", "Unknown")
        by_source[source] = by_source.get(source, 0) + 1

        # By country
        country = ppa.get("country")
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
        if capacity and isinstance(capacity, (int, float)):
            with_capacity.append(ppa)
            total_capacity += capacity

        # Term
        term = ppa.get("term_years")
        if term and isinstance(term, (int, float)):
            with_term.append(ppa)

    print(f"\n{'='*50}")
    print("SUMMARY STATISTICS")
    print("="*50)
    print(f"\nTotal PPAs/Documents Found: {total}")
    print(f"Coal-Related PPAs: {len(coal_ppas)}")
    print(f"PPAs with Capacity Data: {len(with_capacity)}")
    print(f"Total Capacity: {total_capacity:,.0f} MW")

    if with_capacity:
        capacities = [p["capacity_mw"] for p in with_capacity]
        print(f"Average Capacity: {sum(capacities)/len(capacities):,.0f} MW")
        print(f"Largest Single PPA: {max(capacities):,.0f} MW")

    if with_term:
        terms = [p["term_years"] for p in with_term]
        print(f"\nContract Term Data: {len(with_term)} PPAs")
        print(f"Average Term: {sum(terms)/len(terms):.1f} years")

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

    # Detailed listing
    print(f"\n{'='*50}")
    print("DETAILED PPA LISTING")
    print("="*50)

    for i, ppa in enumerate(unique_ppas, 1):
        print(f"\n[{i}] {ppa.get('title', 'Unknown')[:70]}")
        print(f"    Source: {ppa.get('source', 'N/A')}")
        if ppa.get('company'):
            print(f"    Company: {ppa.get('company')}")
        print(f"    Country: {ppa.get('country', 'N/A')}")
        if ppa.get('state'):
            print(f"    State: {ppa.get('state')}")
        print(f"    Fuel Type: {ppa.get('fuel_type', 'N/A')}")
        print(f"    Capacity: {ppa.get('capacity_mw', 'N/A')} MW")
        print(f"    Term: {ppa.get('term_years', 'N/A')} years")
        if ppa.get('price_per_mwh'):
            print(f"    Price: ${ppa.get('price_per_mwh')}/MWh")
        print(f"    URL: {ppa.get('url', 'N/A')[:70]}...")

    # Save reports
    report = {
        "generated_at": datetime.now().isoformat(),
        "total_ppas": total,
        "coal_ppas": len(coal_ppas),
        "total_capacity_mw": total_capacity,
        "statistics": {
            "by_source": by_source,
            "by_country": by_country,
            "by_fuel_type": by_fuel,
        },
        "ppas": unique_ppas,
    }

    # Save JSON
    json_file = "data/reports/ppa_collection_full.json"
    with open(json_file, "w") as f:
        json.dump(report, f, indent=2, default=str)

    # Save CSV
    csv_file = "data/reports/ppas_catalog.csv"
    with open(csv_file, "w") as f:
        headers = ["ID", "Title", "Source", "Company", "Country", "State", "Fuel_Type", "Capacity_MW", "Term_Years", "Price_MWh", "Document_Type", "URL"]
        f.write(",".join(headers) + "\n")

        for i, ppa in enumerate(unique_ppas, 1):
            row = [
                str(i),
                f'"{(ppa.get("title") or "")[:50]}"',
                str(ppa.get("source") or ""),
                str(ppa.get("company") or ""),
                str(ppa.get("country") or ""),
                str(ppa.get("state") or ""),
                str(ppa.get("fuel_type") or ""),
                str(ppa.get("capacity_mw") or ""),
                str(ppa.get("term_years") or ""),
                str(ppa.get("price_per_mwh") or ""),
                str(ppa.get("document_type") or ""),
                (ppa.get("url") or "")[:100],
            ]
            f.write(",".join(row) + "\n")

    print(f"\n\nReports saved to:")
    print(f"  - {json_file}")
    print(f"  - {csv_file}")

    return unique_ppas


def main():
    print("="*70)
    print("EXTENDED PPA FINDER")
    print(f"Started: {datetime.now().isoformat()}")
    print("="*70)

    all_ppas = []

    # 1. SEC EDGAR - Known PPAs
    sec_ppas = fetch_direct_sec_ppas()
    all_ppas.extend(sec_ppas)

    # 2. World Bank / PPIAF
    wb_ppas = search_world_bank_ppas()
    all_ppas.extend(wb_ppas)

    # 3. India CERC
    india_ppas = search_india_cerc()
    all_ppas.extend(india_ppas)

    # 4. Asian Development Bank
    adb_ppas = search_adb_projects()
    all_ppas.extend(adb_ppas)

    # 5. Philippines ERC
    ph_ppas = search_philippines_erc()
    all_ppas.extend(ph_ppas)

    # Generate report
    final_ppas = generate_detailed_report(all_ppas)

    print("\n" + "="*70)
    print(f"COLLECTION COMPLETE - {len(final_ppas)} unique PPAs found")
    print("="*70)


if __name__ == "__main__":
    main()
