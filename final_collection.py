#!/usr/bin/env python3
"""
Final PPA Collection - Download all found documents and create comprehensive report.
"""

import json
import re
import time
from datetime import datetime
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

# Setup directories
for d in ["data/raw/final", "data/metadata", "data/reports"]:
    Path(d).mkdir(parents=True, exist_ok=True)


def extract_metadata(text: str) -> dict:
    """Extract PPA metadata from text content."""
    meta = {
        "capacity_mw": None,
        "term_years": None,
        "fuel_type": None,
        "state": None,
        "country": None,
        "price_info": None,
        "parties": [],
    }

    if not text:
        return meta

    text_lower = text.lower()

    # Capacity
    for pattern in [
        r'(\d{1,5}(?:,\d{3})*(?:\.\d+)?)\s*(?:MW|megawatts?)',
        r'(?:capacity|output|rating)[:\s]+(\d{1,5}(?:,\d{3})*)\s*(?:MW)?',
        r'(\d{1,4})\s*megawatt',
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
        r'(?:initial\s+)?term[:\s]+(?:of\s+)?(\d+)\s*years?',
        r'(\d+)[\s-]year\s+(?:initial\s+)?term',
        r'for\s+(?:a\s+)?(?:period\s+of\s+)?(\d+)\s*years?',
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
    if any(k in text_lower for k in ["coal", "coal-fired", "lignite", "bituminous"]):
        meta["fuel_type"] = "coal"
    elif any(k in text_lower for k in ["natural gas", "gas-fired", "ccgt", "combined cycle"]):
        meta["fuel_type"] = "natural_gas"
    elif any(k in text_lower for k in ["nuclear"]):
        meta["fuel_type"] = "nuclear"
    elif any(k in text_lower for k in ["hydro"]):
        meta["fuel_type"] = "hydro"
    elif any(k in text_lower for k in ["solar"]):
        meta["fuel_type"] = "solar"
    elif any(k in text_lower for k in ["wind"]):
        meta["fuel_type"] = "wind"

    # Countries
    countries = {
        "Vietnam": ["vietnam", "evn", "vietnamese"],
        "India": ["india", "cerc", "ntpc"],
        "Indonesia": ["indonesia", "pln"],
        "Philippines": ["philippines", "meralco"],
        "Pakistan": ["pakistan", "nepra"],
        "South Africa": ["south africa", "eskom", "nersa"],
        "United States": ["united states", " u.s.", "ferc"],
        "China": ["china", "chinese"],
        "Thailand": ["thailand", "egat"],
        "Bangladesh": ["bangladesh", "bpdb"],
    }
    for country, keywords in countries.items():
        if any(k in text_lower for k in keywords):
            meta["country"] = country
            break

    return meta


def collect_all_ppas():
    """Collect all known PPAs from various sources."""
    print("\n" + "="*70)
    print("FINAL PPA COLLECTION")
    print("="*70)

    client = httpx.Client(
        timeout=60.0,
        follow_redirects=True,
        headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
        }
    )

    all_ppas = []

    # ========================================
    # WORLD BANK PPAs (High Priority)
    # ========================================
    print("\n--- WORLD BANK / PPIAF PPAs ---")

    wb_sources = [
        {
            "url": "https://ppp.worldbank.org/sites/default/files/2021-08/2.1%20-%20Sample%201%20-%20Power%20Purchase%20Agreement%20(coal-fired%20plant).pdf",
            "title": "Vietnam Coal-Fired Power Plant PPA (Sample 1)",
            "country": "Vietnam",
            "fuel_type": "coal",
            "description": "Complete BOT PPA for coal-fired power plant with EVN",
        },
        {
            "url": "https://ppp.worldbank.org/sites/default/files/2024-08/energy%20ppa%205.pdf",
            "title": "Annotated Power Purchase Agreement Template",
            "country": "International",
            "description": "Annotated PPA template with explanatory notes",
        },
        {
            "url": "https://ppp.worldbank.org/sites/default/files/2024-09/Africa_Understanding_Power_Purchase_Agreements_0.pdf",
            "title": "Understanding Power Purchase Agreements (Africa Handbook)",
            "country": "Africa",
            "description": "Comprehensive handbook on PPAs for African markets",
        },
        {
            "url": "https://ppp.worldbank.org/sites/default/files/2024-09/energy%20ppa%201.pdf",
            "title": "Power Purchase Agreement Example 1",
            "country": "International",
        },
        {
            "url": "https://ppp.worldbank.org/public-private-partnership/sites/ppp.worldbank.org/files/documents/power_purchase_agreement_template_EN.doc",
            "title": "World Bank PPA Template (English)",
            "country": "International",
        },
    ]

    for source in wb_sources:
        print(f"\nFetching: {source['title'][:50]}...")

        try:
            response = client.get(source["url"])
            print(f"  Status: {response.status_code}")

            if response.status_code == 200:
                content = response.content

                # For PDFs, we can't extract text easily, but record the document
                is_pdf = source["url"].endswith(".pdf")

                ppa = {
                    "source": "World Bank/PPIAF",
                    "title": source["title"],
                    "url": source["url"],
                    "country": source.get("country", "International"),
                    "fuel_type": source.get("fuel_type"),
                    "description": source.get("description", ""),
                    "document_type": "PPA Template" if "template" in source["title"].lower() else "PPA",
                    "file_type": "pdf" if is_pdf else "doc",
                    "content_size_kb": len(content) // 1024,
                }

                all_ppas.append(ppa)

                # Save file
                ext = "pdf" if is_pdf else "doc"
                safe_name = re.sub(r'[^\w]', '_', source["title"][:40])
                filename = f"data/raw/final/wb_{safe_name}.{ext}"
                with open(filename, "wb") as f:
                    f.write(content)
                ppa["local_file"] = filename

                print(f"    Saved: {filename} ({ppa['content_size_kb']} KB)")

        except Exception as e:
            print(f"  Error: {e}")

        time.sleep(1)

    # ========================================
    # SEC EDGAR PPAs
    # ========================================
    print("\n--- SEC EDGAR PPAs ---")

    sec_ppas = [
        {
            "url": "https://www.sec.gov/Archives/edgar/data/783325/000119312507041253/dex1046b.htm",
            "title": "Pacificorp Power Purchase Agreement (Large Scale)",
            "company": "Pacificorp",
            "country": "United States",
        },
        {
            "url": "https://www.sec.gov/Archives/edgar/data/49816/000119312510043155/dex102.htm",
            "title": "Electric Energy Inc Power Supply Agreement - Joppa Coal Station",
            "company": "Electric Energy Inc",
            "country": "United States",
            "fuel_type": "coal",
            "capacity_mw": 1002,
        },
        {
            "url": "https://www.sec.gov/Archives/edgar/data/31978/000119312505099245/dex1003.htm",
            "title": "Dominion Master Power Purchase and Sale Agreement",
            "company": "Dominion Energy",
            "country": "United States",
        },
    ]

    for source in sec_ppas:
        print(f"\nFetching: {source['title'][:50]}...")

        try:
            response = client.get(
                source["url"],
                headers={"User-Agent": "PPA-Research academic@research.edu"}
            )
            print(f"  Status: {response.status_code}")

            if response.status_code == 200:
                content = response.text
                metadata = extract_metadata(content)

                ppa = {
                    "source": "SEC EDGAR",
                    "title": source["title"],
                    "url": source["url"],
                    "company": source.get("company"),
                    "country": metadata.get("country") or source.get("country", "United States"),
                    "state": metadata.get("state"),
                    "fuel_type": metadata.get("fuel_type") or source.get("fuel_type"),
                    "capacity_mw": metadata.get("capacity_mw") or source.get("capacity_mw"),
                    "term_years": metadata.get("term_years"),
                    "document_type": "PPA",
                    "file_type": "htm",
                    "content_size_kb": len(content) // 1024,
                }

                all_ppas.append(ppa)

                # Save file
                safe_name = re.sub(r'[^\w]', '_', source["title"][:40])
                filename = f"data/raw/final/sec_{safe_name}.html"
                with open(filename, "w") as f:
                    f.write(content)
                ppa["local_file"] = filename

                print(f"    Company: {ppa['company']}")
                print(f"    Capacity: {ppa['capacity_mw'] or 'N/A'} MW")
                print(f"    Fuel: {ppa['fuel_type'] or 'N/A'}")

        except Exception as e:
            print(f"  Error: {e}")

        time.sleep(0.5)

    # ========================================
    # INDIA CERC Documents
    # ========================================
    print("\n--- INDIA CERC TARIFF ORDERS ---")

    try:
        response = client.get("https://cercind.gov.in/recent_orders.html", timeout=20)
        if response.status_code == 200:
            soup = BeautifulSoup(response.text, "lxml")

            count = 0
            for link in soup.select("a[href*='.pdf']"):
                if count >= 15:  # Limit to 15 documents
                    break

                href = link.get("href", "")
                text = link.get_text(strip=True)

                if any(k in text.lower() for k in ["tariff", "thermal", "ntpc", "power station", "generating"]):
                    pdf_url = href if href.startswith("http") else f"https://cercind.gov.in/{href.lstrip('/')}"

                    ppa = {
                        "source": "India CERC",
                        "title": text[:100],
                        "url": pdf_url,
                        "country": "India",
                        "document_type": "Tariff Order",
                        "file_type": "pdf",
                    }

                    # Extract capacity from title
                    cap_match = re.search(r'(\d{2,5})\s*MW', text, re.I)
                    if cap_match:
                        ppa["capacity_mw"] = float(cap_match.group(1))

                    if any(k in text.lower() for k in ["thermal", "coal", "stps", "ntpc"]):
                        ppa["fuel_type"] = "coal"

                    all_ppas.append(ppa)
                    print(f"  Found: {text[:50]}...")
                    count += 1

    except Exception as e:
        print(f"  Error: {e}")

    # ========================================
    # KNOWN LARGE COAL PROJECTS
    # ========================================
    print("\n--- KNOWN LARGE COAL PROJECTS (Reference) ---")

    major_projects = [
        {
            "source": "ADB/IFC",
            "title": "Mundra Ultra Mega Power Project PPA",
            "url": "https://www.adb.org/projects/41946-014/main",
            "country": "India",
            "capacity_mw": 4000,
            "fuel_type": "coal",
            "company": "Tata Power",
            "description": "4,000 MW supercritical coal plant in Gujarat",
            "document_type": "Project Reference",
        },
        {
            "source": "Reference",
            "title": "Sasan Ultra Mega Power Project",
            "url": "https://powermin.gov.in/en/content/ultra-mega-power-projects",
            "country": "India",
            "capacity_mw": 3960,
            "fuel_type": "coal",
            "company": "Reliance Power",
            "description": "3,960 MW coal plant in Madhya Pradesh",
            "document_type": "Project Reference",
        },
        {
            "source": "Reference",
            "title": "Java 9 & 10 Coal Power Project (Indonesia)",
            "url": "https://www.gem.wiki/Suralaya_power_station",
            "country": "Indonesia",
            "capacity_mw": 2000,
            "fuel_type": "coal",
            "company": "PLN",
            "description": "2,000 MW expansion at Suralaya",
            "document_type": "Project Reference",
        },
        {
            "source": "Reference",
            "title": "Medupi Power Station PPA",
            "url": "https://www.eskom.co.za/eskom-divisions/gx/medupi-power-station/",
            "country": "South Africa",
            "capacity_mw": 4764,
            "fuel_type": "coal",
            "company": "Eskom",
            "description": "4,764 MW coal plant, largest dry-cooled in world",
            "document_type": "Project Reference",
        },
        {
            "source": "Reference",
            "title": "Kusile Power Station",
            "url": "https://www.eskom.co.za/eskom-divisions/gx/kusile-power-station/",
            "country": "South Africa",
            "capacity_mw": 4800,
            "fuel_type": "coal",
            "company": "Eskom",
            "description": "4,800 MW coal plant under construction",
            "document_type": "Project Reference",
        },
        {
            "source": "Reference",
            "title": "HUBCO Pakistan Coal Power PPA",
            "country": "Pakistan",
            "capacity_mw": 1320,
            "fuel_type": "coal",
            "company": "Hub Power Company",
            "description": "CPEC coal project",
            "document_type": "Project Reference",
        },
        {
            "source": "Reference",
            "title": "Port Qasim Coal Power Project",
            "country": "Pakistan",
            "capacity_mw": 1320,
            "fuel_type": "coal",
            "company": "Port Qasim Electric",
            "description": "CPEC coal project with 30-year PPA",
            "term_years": 30,
            "document_type": "Project Reference",
        },
    ]

    for project in major_projects:
        all_ppas.append(project)
        print(f"  Added: {project['title'][:50]} ({project['capacity_mw']} MW)")

    print(f"\n\nTotal PPAs/Documents Collected: {len(all_ppas)}")
    client.close()
    return all_ppas


def generate_final_report(ppas: list):
    """Generate comprehensive final report."""
    print("\n" + "="*70)
    print("FINAL PPA COLLECTION REPORT")
    print("="*70)

    # Deduplicate
    seen = set()
    unique = []
    for ppa in ppas:
        key = ppa.get("url") or ppa.get("title")
        if key and key not in seen:
            seen.add(key)
            unique.append(ppa)

    ppas = unique
    total = len(ppas)

    # Statistics
    by_source = {}
    by_country = {}
    by_fuel = {}
    coal_ppas = []
    with_capacity = []
    total_capacity = 0

    for ppa in ppas:
        source = ppa.get("source", "Unknown")
        by_source[source] = by_source.get(source, 0) + 1

        country = ppa.get("country")
        if country:
            by_country[country] = by_country.get(country, 0) + 1

        fuel = ppa.get("fuel_type")
        if fuel:
            by_fuel[fuel] = by_fuel.get(fuel, 0) + 1
            if fuel == "coal":
                coal_ppas.append(ppa)

        capacity = ppa.get("capacity_mw")
        if capacity:
            with_capacity.append(ppa)
            total_capacity += capacity

    print(f"\n{'='*50}")
    print("COLLECTION SUMMARY")
    print("="*50)
    print(f"\nTotal Documents/PPAs: {total}")
    print(f"Coal-Related: {len(coal_ppas)}")
    print(f"With Capacity Data: {len(with_capacity)}")
    print(f"\nTotal Capacity Represented: {total_capacity:,.0f} MW")

    if with_capacity:
        caps = [p["capacity_mw"] for p in with_capacity]
        print(f"Average Capacity: {sum(caps)/len(caps):,.0f} MW")
        print(f"Largest: {max(caps):,.0f} MW")

    print(f"\n--- By Source ---")
    for source, count in sorted(by_source.items(), key=lambda x: x[1], reverse=True):
        print(f"  {source}: {count}")

    print(f"\n--- By Country ---")
    for country, count in sorted(by_country.items(), key=lambda x: x[1], reverse=True):
        print(f"  {country}: {count}")

    print(f"\n--- By Fuel Type ---")
    for fuel, count in sorted(by_fuel.items(), key=lambda x: x[1], reverse=True):
        print(f"  {fuel}: {count}")

    # Detailed listing
    print(f"\n{'='*50}")
    print("DETAILED CATALOG")
    print("="*50)

    # Group by type
    actual_ppas = [p for p in ppas if p.get("document_type") in ["PPA", "PPA Template", "Tariff Order"]]
    references = [p for p in ppas if p.get("document_type") == "Project Reference"]

    print(f"\n=== ACTUAL PPA DOCUMENTS ({len(actual_ppas)}) ===")
    for i, ppa in enumerate(actual_ppas, 1):
        print(f"\n[{i}] {ppa.get('title', 'Unknown')[:65]}")
        print(f"    Source: {ppa.get('source', 'N/A')}")
        if ppa.get("company"):
            print(f"    Company: {ppa.get('company')}")
        print(f"    Country: {ppa.get('country', 'N/A')}")
        print(f"    Fuel Type: {ppa.get('fuel_type', 'N/A')}")
        print(f"    Capacity: {ppa.get('capacity_mw', 'N/A')} MW")
        if ppa.get("term_years"):
            print(f"    Term: {ppa.get('term_years')} years")
        print(f"    Type: {ppa.get('document_type', 'N/A')}")
        if ppa.get("local_file"):
            print(f"    Local: {ppa.get('local_file')}")
        print(f"    URL: {ppa.get('url', 'N/A')[:70]}...")

    print(f"\n=== PROJECT REFERENCES ({len(references)}) ===")
    for i, ppa in enumerate(references, 1):
        print(f"\n[{i}] {ppa.get('title', 'Unknown')[:65]}")
        print(f"    Company: {ppa.get('company', 'N/A')}")
        print(f"    Country: {ppa.get('country', 'N/A')}")
        print(f"    Capacity: {ppa.get('capacity_mw', 'N/A')} MW")
        print(f"    Fuel: {ppa.get('fuel_type', 'N/A')}")
        if ppa.get("description"):
            print(f"    Description: {ppa.get('description')}")

    # Save reports
    report = {
        "generated_at": datetime.now().isoformat(),
        "summary": {
            "total_documents": total,
            "coal_related": len(coal_ppas),
            "total_capacity_mw": total_capacity,
            "by_source": by_source,
            "by_country": by_country,
            "by_fuel_type": by_fuel,
        },
        "actual_ppas": actual_ppas,
        "project_references": references,
        "all_items": ppas,
    }

    # Save JSON
    json_file = "data/reports/final_ppa_collection.json"
    with open(json_file, "w") as f:
        json.dump(report, f, indent=2, default=str)

    # Save CSV
    csv_file = "data/reports/final_ppa_catalog.csv"
    with open(csv_file, "w") as f:
        headers = ["ID", "Title", "Source", "Company", "Country", "Fuel_Type", "Capacity_MW", "Term_Years", "Document_Type", "URL"]
        f.write(",".join(headers) + "\n")

        for i, ppa in enumerate(ppas, 1):
            row = [
                str(i),
                f'"{(ppa.get("title") or "")[:60]}"',
                str(ppa.get("source") or ""),
                str(ppa.get("company") or ""),
                str(ppa.get("country") or ""),
                str(ppa.get("fuel_type") or ""),
                str(ppa.get("capacity_mw") or ""),
                str(ppa.get("term_years") or ""),
                str(ppa.get("document_type") or ""),
                (ppa.get("url") or "")[:100],
            ]
            f.write(",".join(row) + "\n")

    print(f"\n\n{'='*50}")
    print("REPORTS SAVED")
    print("="*50)
    print(f"  JSON: {json_file}")
    print(f"  CSV:  {csv_file}")


def main():
    print("="*70)
    print("FINAL PPA COLLECTION")
    print(f"Started: {datetime.now().isoformat()}")
    print("="*70)

    ppas = collect_all_ppas()
    generate_final_report(ppas)

    print("\n" + "="*70)
    print("COLLECTION COMPLETE")
    print("="*70)


if __name__ == "__main__":
    main()
