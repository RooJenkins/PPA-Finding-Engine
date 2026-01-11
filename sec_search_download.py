#!/usr/bin/env python3
"""
Use SEC EDGAR full-text search to find and download actual PPA documents.
"""

import os
import requests
import time
import re
import json
from bs4 import BeautifulSoup

BASE_DIR = "/Users/roo/PPA/data/ppa_sections"
HEADERS = {"User-Agent": "PPA-Research academic@university.edu"}

def sec_fulltext_search(query, forms="8-K,10-K,10-Q"):
    """Search SEC EDGAR full-text."""
    url = f"https://efts.sec.gov/LATEST/search-index?q={requests.utils.quote(query)}&forms={forms}&dateRange=custom&startdt=2010-01-01&enddt=2024-12-31"

    try:
        resp = requests.get(url, headers=HEADERS, timeout=30)
        if resp.status_code == 200:
            return resp.json()
    except Exception as e:
        print(f"  Search error: {e}")

    return None

def get_filing_documents(cik, accession):
    """Get list of documents in a filing."""
    cik_clean = str(cik).lstrip("0")
    acc_clean = accession.replace("-", "")

    # Try the index JSON
    url = f"https://www.sec.gov/Archives/edgar/data/{cik_clean}/{acc_clean}/index.json"

    try:
        resp = requests.get(url, headers=HEADERS, timeout=30)
        if resp.status_code == 200:
            return resp.json()
    except:
        pass

    return None

def download_document(cik, accession, filename, folder, display_name):
    """Download a document from SEC."""
    cik_clean = str(cik).lstrip("0")
    acc_clean = accession.replace("-", "")

    url = f"https://www.sec.gov/Archives/edgar/data/{cik_clean}/{acc_clean}/{filename}"

    try:
        resp = requests.get(url, headers=HEADERS, timeout=60)
        if resp.status_code == 200 and len(resp.content) > 500:
            # Determine extension
            if b"%PDF" in resp.content[:10]:
                ext = ".pdf"
            elif b"<html" in resp.content[:500].lower() or b"<!doctype" in resp.content[:500].lower():
                ext = ".html"
            else:
                ext = os.path.splitext(filename)[1] or ".txt"

            os.makedirs(folder, exist_ok=True)
            safe_name = re.sub(r'[^\w\-]', '_', display_name)[:60]
            filepath = os.path.join(folder, f"{safe_name}{ext}")

            with open(filepath, 'wb') as f:
                f.write(resp.content)

            print(f"  + {safe_name}{ext} ({len(resp.content):,} bytes)")
            return filepath
    except Exception as e:
        print(f"  - Error: {e}")

    return None

def search_and_download(query, energy_type, max_results=10):
    """Search for PPAs and download exhibits."""
    print(f"\n  Searching: {query}")

    results = sec_fulltext_search(query)
    if not results:
        return 0

    hits = results.get("hits", {}).get("hits", [])
    print(f"  Found {len(hits)} results")

    downloaded = 0
    folder = os.path.join(BASE_DIR, energy_type)

    for hit in hits[:max_results]:
        source = hit.get("_source", {})
        ciks = source.get("ciks", [])
        accession = source.get("adsh", "")
        company = source.get("display_names", ["Unknown"])[0] if source.get("display_names") else "Unknown"
        form = source.get("form", "")
        file_date = source.get("file_date", "")

        if not ciks or not accession:
            continue

        cik = ciks[0]

        # Get filing documents
        docs_data = get_filing_documents(cik, accession)
        if not docs_data:
            continue

        items = docs_data.get("directory", {}).get("item", [])

        # Look for exhibits (ex10, ex99, etc.)
        for item in items:
            name = item.get("name", "").lower()
            desc = item.get("type", "").lower()

            # Skip main form document, look for exhibits
            if any(x in name for x in ["ex10", "ex-10", "ex99", "ex-99", "exhibit"]):
                display = f"sec_{company[:20]}_{form}_{file_date}"
                path = download_document(cik, accession, item.get("name"), folder, display)
                if path:
                    downloaded += 1
                    break  # One per filing

        time.sleep(0.5)

    return downloaded

def main():
    print("=" * 60)
    print("SEC EDGAR FULL-TEXT SEARCH - PPA DOWNLOADS")
    print("=" * 60)

    total = 0

    # Solar PPAs
    print("\n[SOLAR PPAs]")
    solar_queries = [
        '"solar power purchase agreement"',
        '"solar PPA" exhibit',
        '"photovoltaic purchase agreement"',
        '"solar energy agreement"',
    ]
    for q in solar_queries:
        total += search_and_download(q, "solar", max_results=5)
        time.sleep(1)

    # Wind PPAs
    print("\n[WIND PPAs]")
    wind_queries = [
        '"wind power purchase agreement"',
        '"wind energy agreement"',
        '"wind PPA" exhibit',
        '"wind generation agreement"',
    ]
    for q in wind_queries:
        total += search_and_download(q, "wind", max_results=5)
        time.sleep(1)

    # Nuclear
    print("\n[NUCLEAR PPAs]")
    nuclear_queries = [
        '"nuclear power purchase"',
        '"nuclear generation agreement"',
        '"atomic energy agreement"',
    ]
    for q in nuclear_queries:
        total += search_and_download(q, "nuclear", max_results=3)
        time.sleep(1)

    # Hydro
    print("\n[HYDRO PPAs]")
    hydro_queries = [
        '"hydroelectric power purchase"',
        '"hydro PPA"',
        '"hydropower agreement"',
    ]
    for q in hydro_queries:
        total += search_and_download(q, "hydro", max_results=5)
        time.sleep(1)

    # Geothermal
    print("\n[GEOTHERMAL PPAs]")
    geo_queries = [
        '"geothermal power purchase"',
        '"geothermal PPA"',
    ]
    for q in geo_queries:
        total += search_and_download(q, "other", max_results=3)
        time.sleep(1)

    # Battery/Storage
    print("\n[BATTERY/STORAGE PPAs]")
    battery_queries = [
        '"battery storage agreement"',
        '"energy storage PPA"',
    ]
    for q in battery_queries:
        total += search_and_download(q, "other", max_results=3)
        time.sleep(1)

    # Summary
    print("\n" + "=" * 60)
    print("FINAL COUNTS BY ENERGY TYPE")
    print("=" * 60)

    grand_total = 0
    for energy_type in ["coal", "gas", "hydro", "nuclear", "solar", "wind", "transmission", "other"]:
        folder = os.path.join(BASE_DIR, energy_type)
        if os.path.exists(folder):
            files = [f for f in os.listdir(folder) if os.path.isfile(os.path.join(folder, f))]
            grand_total += len(files)
            print(f"\n{energy_type.upper()}: {len(files)} files")
            for f in files[:5]:
                print(f"  - {f}")
            if len(files) > 5:
                print(f"  ... and {len(files) - 5} more")

    print(f"\n\nGRAND TOTAL: {grand_total} PPA documents")
    print(f"New downloads this session: {total}")

if __name__ == "__main__":
    main()
