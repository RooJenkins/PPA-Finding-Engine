#!/usr/bin/env python3
"""
Download actual solar and wind PPAs from SEC EDGAR.
"""

import os
import requests
import time
import re
from bs4 import BeautifulSoup
import json

BASE_DIR = "/Users/roo/PPA/data/ppa_sections"
HEADERS = {"User-Agent": "PPA-Research academic@university.edu"}

def get_sec_filings(company_cik, form_type="8-K"):
    """Get recent filings for a company."""
    url = f"https://data.sec.gov/submissions/CIK{str(company_cik).zfill(10)}.json"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=30)
        if resp.status_code == 200:
            return resp.json()
    except:
        pass
    return None

def download_exhibit(cik, accession, exhibit_name, folder, company_name):
    """Download a specific exhibit."""
    try:
        cik_clean = str(cik).lstrip("0")
        acc_clean = accession.replace("-", "")

        exhibit_url = f"https://www.sec.gov/Archives/edgar/data/{cik_clean}/{acc_clean}/{exhibit_name}"
        resp = requests.get(exhibit_url, headers=HEADERS, timeout=30)

        if resp.status_code == 200 and len(resp.content) > 1000:
            ext = ".html" if b"<html" in resp.content[:500].lower() else ".txt"
            safe_name = re.sub(r'[^\w\-]', '_', f"sec_{company_name}_{accession[:10]}")[:60]
            filepath = os.path.join(folder, f"{safe_name}{ext}")

            with open(filepath, 'wb') as f:
                f.write(resp.content)

            print(f"  + {safe_name}{ext} ({len(resp.content):,} bytes)")
            return filepath

    except Exception as e:
        pass

    return None

def search_company_ppas(company_name, cik, energy_type):
    """Search a company's filings for PPAs."""
    print(f"\n  Searching {company_name}...")

    data = get_sec_filings(cik)
    if not data:
        return []

    filings = data.get("filings", {}).get("recent", {})
    forms = filings.get("form", [])
    accessions = filings.get("accessionNumber", [])
    primary_docs = filings.get("primaryDocument", [])
    descriptions = filings.get("primaryDocDescription", [])
    dates = filings.get("filingDate", [])

    downloaded = []
    folder = os.path.join(BASE_DIR, energy_type)
    os.makedirs(folder, exist_ok=True)

    for i, (form, acc, doc, desc, date) in enumerate(zip(forms, accessions, primary_docs, descriptions, dates)):
        if i > 50:  # Limit search depth
            break

        # Look for 8-K and 10-K with material contracts
        if form in ["8-K", "8-K/A", "10-K", "10-Q"]:
            desc_lower = (desc or "").lower()

            # Check if it might be a PPA
            if any(kw in desc_lower for kw in ["power purchase", "ppa", "agreement", "contract", "exhibit"]):

                # Get the filing index to find exhibits
                cik_clean = str(cik).lstrip("0")
                acc_clean = acc.replace("-", "")
                index_url = f"https://www.sec.gov/Archives/edgar/data/{cik_clean}/{acc_clean}/{acc}-index.html"

                try:
                    resp = requests.get(index_url, headers=HEADERS, timeout=20)
                    if resp.status_code == 200:
                        soup = BeautifulSoup(resp.text, 'html.parser')

                        # Find exhibit 10.x links (material contracts)
                        for link in soup.find_all('a', href=True):
                            href = link['href']
                            text = (link.get_text() or "").lower()

                            if ('ex10' in href.lower() or 'exhibit' in href.lower() or
                                'power' in text or 'agreement' in text or 'ppa' in text):

                                exhibit_name = href.split('/')[-1]
                                path = download_exhibit(cik, acc, exhibit_name, folder, company_name)
                                if path:
                                    downloaded.append(path)
                                    break

                    time.sleep(0.3)

                except Exception as e:
                    pass

        if len(downloaded) >= 3:  # Limit per company
            break

    return downloaded

def main():
    print("=" * 60)
    print("SEC EDGAR - RENEWABLE ENERGY PPAs")
    print("=" * 60)

    # Major solar companies with CIKs
    solar_companies = [
        ("First Solar Inc", "1274494", "solar"),
        ("SunPower Corp", "867773", "solar"),
        ("Sunrun Inc", "1469367", "solar"),
        ("Array Technologies", "1820721", "solar"),
        ("Sunnova Energy", "1772695", "solar"),
        ("Clearway Energy", "1567683", "solar"),
        ("NextEra Energy Partners", "1603145", "solar"),
        ("TerraForm Power", "1587732", "solar"),
    ]

    # Major wind companies
    wind_companies = [
        ("NextEra Energy", "753308", "wind"),
        ("Pattern Energy Group", "1538849", "wind"),
        ("Avangrid Inc", "1634997", "wind"),
        ("TPI Composites", "1455684", "wind"),  # Wind blade manufacturer
        ("Orsted", "1835632", "wind"),  # Danish wind developer
    ]

    # Nuclear companies
    nuclear_companies = [
        ("Constellation Energy", "1868275", "nuclear"),
        ("Exelon Corp", "1109357", "nuclear"),
        ("Entergy Corp", "65984", "nuclear"),
        ("Duke Energy", "1326160", "nuclear"),
    ]

    # Hydro companies
    hydro_companies = [
        ("Brookfield Renewable", "1574573", "hydro"),
        ("Idaho Power", "49648", "hydro"),
        ("Portland General Electric", "784977", "hydro"),
        ("PG&E Corp", "1004980", "hydro"),
    ]

    total = 0

    print("\n[SOLAR Companies]")
    for company, cik, energy_type in solar_companies:
        paths = search_company_ppas(company, cik, energy_type)
        total += len(paths)
        time.sleep(0.5)

    print("\n[WIND Companies]")
    for company, cik, energy_type in wind_companies:
        paths = search_company_ppas(company, cik, energy_type)
        total += len(paths)
        time.sleep(0.5)

    print("\n[NUCLEAR Companies]")
    for company, cik, energy_type in nuclear_companies:
        paths = search_company_ppas(company, cik, energy_type)
        total += len(paths)
        time.sleep(0.5)

    print("\n[HYDRO Companies]")
    for company, cik, energy_type in hydro_companies:
        paths = search_company_ppas(company, cik, energy_type)
        total += len(paths)
        time.sleep(0.5)

    # Summary
    print("\n" + "=" * 60)
    print("FINAL COUNTS")
    print("=" * 60)

    for energy_type in ["coal", "gas", "hydro", "nuclear", "solar", "wind"]:
        folder = os.path.join(BASE_DIR, energy_type)
        if os.path.exists(folder):
            files = [f for f in os.listdir(folder) if os.path.isfile(os.path.join(folder, f))]
            print(f"\n{energy_type.upper()}: {len(files)} files")

    print(f"\n\nTotal new files downloaded: {total}")

if __name__ == "__main__":
    main()
