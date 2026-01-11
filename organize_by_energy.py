#!/usr/bin/env python3
"""
Organize PPA sections by energy type and expand collection to include all fuel types.
"""

import os
import shutil
import requests
import time
import json
import re
from urllib.parse import quote_plus

BASE_DIR = "/Users/roo/PPA/data/ppa_sections"
HEADERS = {"User-Agent": "PPA-Research academic@university.edu"}

# Energy type categories
ENERGY_TYPES = {
    "coal": ["thermal", "stps", "coal", "kahalgaon", "singrauli", "vindhyachal",
             "simhadri", "mauda", "ntpl", "bhilai", "lignite", "talcher", "ramagundam",
             "korba", "rihand", "dadri", "unchahar", "fgutpp", "barh", "sipat"],
    "gas": ["gas", "sugen", "anta", "auraiya", "faridabad", "kawas", "gandhar",
            "jhanor", "rgppl", "ccgt", "combined cycle", "lng", "natural gas"],
    "hydro": ["hydro", "nimoo", "bazgo", "uri", "karcham", "wangtoo", "dhauliganga",
              "nathpa", "jhakri", "rangit", "tanakpur", "tehri", "salal", "chamera",
              "dulhasti", "sewa", "subansiri", "loktak", "kopili", "doyang", "umiam"],
    "nuclear": ["nuclear", "atomic", "kudankulam", "tarapur", "rawatbhata", "kaiga",
                "kalpakkam", "narora"],
    "solar": ["solar", "photovoltaic", " pv ", "sunedison", "first solar", "sunpower"],
    "wind": ["wind", "vestas", "siemens gamesa", "ge wind", "turbine"],
    "transmission": ["transmission", "765 kv", "400 kv", "220 kv", "132 kv", "substation",
                     "lilo", "mvar", "interconnect"]
}

def classify_file(filename):
    """Classify a file by energy type based on filename."""
    fname_lower = filename.lower()

    # Check each energy type
    for energy_type, keywords in ENERGY_TYPES.items():
        for keyword in keywords:
            if keyword.lower() in fname_lower:
                return energy_type

    return "other"

def organize_existing_files():
    """Organize existing files into subfolders by energy type."""
    # Create subfolders
    for energy_type in list(ENERGY_TYPES.keys()) + ["other"]:
        folder = os.path.join(BASE_DIR, energy_type)
        os.makedirs(folder, exist_ok=True)
        print(f"Created folder: {folder}")

    # Move files
    counts = {}
    for filename in os.listdir(BASE_DIR):
        filepath = os.path.join(BASE_DIR, filename)
        if os.path.isfile(filepath):
            energy_type = classify_file(filename)
            dest_folder = os.path.join(BASE_DIR, energy_type)
            dest_path = os.path.join(dest_folder, filename)

            try:
                shutil.move(filepath, dest_path)
                counts[energy_type] = counts.get(energy_type, 0) + 1
            except Exception as e:
                print(f"Error moving {filename}: {e}")

    print("\n=== Organization Summary ===")
    for energy_type, count in sorted(counts.items()):
        print(f"  {energy_type}: {count} files")

    return counts

def search_sec_solar_wind():
    """Search SEC EDGAR for solar and wind PPAs."""
    results = []

    # Major solar/wind companies and utilities
    solar_wind_searches = [
        # Solar companies
        ("NextEra Energy", "power purchase agreement solar"),
        ("First Solar", "power purchase agreement"),
        ("SunPower", "power purchase agreement"),
        ("Sunrun", "power purchase agreement"),
        ("Clearway Energy", "solar PPA"),
        ("Pattern Energy", "wind PPA"),
        ("Avangrid Renewables", "power purchase agreement"),
        ("Invenergy", "power purchase agreement"),
        # Utilities with solar/wind PPAs
        ("Duke Energy", "solar power purchase agreement"),
        ("Dominion Energy", "wind power purchase agreement"),
        ("Southern Company", "solar PPA"),
        ("Xcel Energy", "wind power purchase agreement"),
        ("PG&E", "solar power purchase agreement"),
        ("SCE", "wind power purchase agreement"),
        ("AES Corporation", "solar power purchase agreement"),
    ]

    for company, query in solar_wind_searches[:8]:  # Limit to avoid rate limiting
        try:
            search_url = f"https://efts.sec.gov/LATEST/search-index?q={quote_plus(query)}&dateRange=custom&startdt=2010-01-01&enddt=2024-12-31&forms=8-K,10-K,10-Q"

            resp = requests.get(search_url, headers=HEADERS, timeout=30)
            if resp.status_code == 200:
                data = resp.json()
                hits = data.get("hits", {}).get("hits", [])

                for hit in hits[:3]:  # Top 3 per search
                    source = hit.get("_source", {})
                    results.append({
                        "company": source.get("display_names", [company])[0] if source.get("display_names") else company,
                        "form": source.get("form", ""),
                        "filed": source.get("file_date", ""),
                        "description": source.get("file_description", ""),
                        "accession": source.get("adsh", ""),
                        "query": query
                    })

            time.sleep(0.5)  # Rate limiting

        except Exception as e:
            print(f"Error searching {company}: {e}")

    return results

def download_sec_filing(accession_no, company_name, energy_type):
    """Download SEC filing and save to appropriate folder."""
    if not accession_no:
        return None

    # Format accession number
    acc_formatted = accession_no.replace("-", "")
    filing_url = f"https://www.sec.gov/Archives/edgar/data/{acc_formatted[:10]}/{acc_formatted}/{accession_no}.txt"

    try:
        # Try to get the filing index
        index_url = f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={quote_plus(company_name)}&type=8-K&dateb=&owner=include&count=10&output=atom"

        resp = requests.get(index_url, headers=HEADERS, timeout=30)
        if resp.status_code == 200:
            return {
                "url": index_url,
                "company": company_name,
                "type": energy_type
            }
    except:
        pass

    return None

def search_nrel_ppa_data():
    """Get NREL solar/wind PPA price data URLs."""
    return [
        {
            "name": "NREL_Utility_Scale_Solar_PPA_Prices_2024",
            "url": "https://www.nrel.gov/docs/fy24osti/87303.pdf",
            "type": "solar",
            "description": "Utility-Scale Solar, 2024 Edition - Annual Technology Baseline"
        },
        {
            "name": "NREL_Wind_PPA_Price_Index_2024",
            "url": "https://www.nrel.gov/docs/fy24osti/88848.pdf",
            "type": "wind",
            "description": "Land-Based Wind Market Report 2024"
        },
        {
            "name": "LBNL_Utility_Scale_Solar_Report",
            "url": "https://emp.lbl.gov/sites/default/files/utility-scale_solar_2023_edition.pdf",
            "type": "solar",
            "description": "LBNL Utility-Scale Solar Empirical Analysis"
        },
        {
            "name": "LBNL_Wind_Technologies_Report",
            "url": "https://emp.lbl.gov/sites/default/files/land-based_wind_2023.pdf",
            "type": "wind",
            "description": "LBNL Land-Based Wind Market Report"
        }
    ]

def search_ferc_ppas():
    """Search FERC for renewable energy PPAs."""
    results = []

    # FERC has qualifying facility (QF) PPAs and renewable energy certificates
    ferc_searches = [
        ("solar", "solar qualifying facility power purchase"),
        ("wind", "wind qualifying facility power purchase"),
        ("hydro", "small hydro qualifying facility"),
        ("biomass", "biomass qualifying facility power purchase"),
        ("geothermal", "geothermal power purchase agreement")
    ]

    for energy_type, query in ferc_searches:
        results.append({
            "source": "FERC",
            "energy_type": energy_type,
            "search_url": f"https://elibrary.ferc.gov/eLibrary/search?q={quote_plus(query)}",
            "description": f"FERC eLibrary search for {energy_type} PPAs"
        })

    return results

def download_renewable_ppas():
    """Download actual renewable energy PPA documents."""
    downloaded = []

    # Known renewable PPA sources
    renewable_sources = [
        # Solar PPAs
        {
            "name": "California_CPUC_Solar_PPA_Template",
            "url": "https://www.cpuc.ca.gov/-/media/cpuc-website/divisions/energy-division/documents/solar/solar-ppa-template.pdf",
            "type": "solar"
        },
        {
            "name": "World_Bank_Solar_IPP_PPA_Template",
            "url": "https://ppp.worldbank.org/public-private-partnership/sites/ppp.worldbank.org/files/2022-04/Solar%20PPA%20Annotated%20Template.pdf",
            "type": "solar"
        },
        # Wind PPAs
        {
            "name": "AESO_Wind_Power_Purchase_Agreement",
            "url": "https://www.aeso.ca/assets/Uploads/REP-Wind-PPA-Template.pdf",
            "type": "wind"
        },
        # Hydro
        {
            "name": "BC_Hydro_EPA_Standing_Offer_Program",
            "url": "https://www.bchydro.com/content/dam/BCHydro/customer-portal/documents/corporate/independent-power-producers-702702702702702702702702702702702702702702702702702702702702702702702702702702702702702702702702702702702702702/standing-offer-program/sop-epa-schedule-1.pdf",
            "type": "hydro"
        },
    ]

    for source in renewable_sources:
        try:
            resp = requests.get(source["url"], headers=HEADERS, timeout=60, allow_redirects=True)
            if resp.status_code == 200 and len(resp.content) > 1000:
                # Determine file extension
                ext = ".pdf" if "pdf" in source["url"].lower() or b"%PDF" in resp.content[:10] else ".html"

                # Save to appropriate folder
                folder = os.path.join(BASE_DIR, source["type"])
                os.makedirs(folder, exist_ok=True)

                filename = f"{source['name']}{ext}"
                filepath = os.path.join(folder, filename)

                with open(filepath, 'wb') as f:
                    f.write(resp.content)

                downloaded.append({
                    "name": source["name"],
                    "type": source["type"],
                    "path": filepath,
                    "size": len(resp.content)
                })
                print(f"Downloaded: {filename} ({len(resp.content)} bytes)")

            time.sleep(0.5)

        except Exception as e:
            print(f"Error downloading {source['name']}: {e}")

    return downloaded

def search_sec_all_energy():
    """Search SEC EDGAR for PPAs across all energy types."""
    results = []

    # Energy-specific SEC searches
    searches = [
        # Solar
        ("solar", "NextEra Energy", "solar power purchase"),
        ("solar", "First Solar", "power purchase agreement"),
        ("solar", "SunPower Corporation", "PPA"),
        ("solar", "Sunrun Inc", "power purchase"),
        ("solar", "Clearway Energy", "solar"),

        # Wind
        ("wind", "NextEra Energy", "wind power purchase"),
        ("wind", "Pattern Energy", "wind PPA"),
        ("wind", "Avangrid", "wind power purchase agreement"),
        ("wind", "TerraForm Power", "wind"),

        # Nuclear
        ("nuclear", "Exelon", "nuclear power purchase"),
        ("nuclear", "Entergy", "nuclear generation"),
        ("nuclear", "Duke Energy", "nuclear"),
        ("nuclear", "Southern Company", "vogtle power purchase"),

        # Hydro
        ("hydro", "PG&E", "hydroelectric power purchase"),
        ("hydro", "Idaho Power", "hydro power purchase"),
        ("hydro", "Avista", "hydro PPA"),

        # Gas (CCGT)
        ("gas", "Calpine", "power purchase agreement"),
        ("gas", "NRG Energy", "gas power purchase"),
        ("gas", "Vistra", "combined cycle PPA"),
    ]

    print("\nSearching SEC EDGAR for PPAs by energy type...")

    for energy_type, company, query in searches[:12]:  # Limit searches
        try:
            search_url = f"https://efts.sec.gov/LATEST/search-index?q={quote_plus(query)}&dateRange=custom&startdt=2015-01-01&enddt=2024-12-31&forms=8-K,10-K"

            resp = requests.get(search_url, headers=HEADERS, timeout=30)
            if resp.status_code == 200:
                data = resp.json()
                hits = data.get("hits", {}).get("hits", [])

                for hit in hits[:2]:
                    source = hit.get("_source", {})
                    results.append({
                        "energy_type": energy_type,
                        "company": company,
                        "form": source.get("form", ""),
                        "filed": source.get("file_date", ""),
                        "accession": source.get("adsh", ""),
                        "cik": source.get("ciks", [""])[0] if source.get("ciks") else ""
                    })

            time.sleep(0.3)

        except Exception as e:
            print(f"  Error: {company} - {e}")

    return results

def download_sec_exhibit(cik, accession, energy_type, company):
    """Download SEC exhibit to appropriate energy folder."""
    if not cik or not accession:
        return None

    try:
        # Get filing index
        acc_clean = accession.replace("-", "")
        index_url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc_clean}/{accession}-index.html"

        resp = requests.get(index_url, headers=HEADERS, timeout=30)
        if resp.status_code == 200:
            # Look for exhibit links (10.1, 10.2, etc are usually material contracts)
            exhibit_patterns = [
                r'href="([^"]*ex10[^"]*\.htm)"',
                r'href="([^"]*exhibit[^"]*\.htm)"',
                r'href="([^"]*ex-10[^"]*\.htm)"'
            ]

            for pattern in exhibit_patterns:
                matches = re.findall(pattern, resp.text, re.IGNORECASE)
                for match in matches[:1]:  # Get first exhibit
                    exhibit_url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc_clean}/{match}"

                    ex_resp = requests.get(exhibit_url, headers=HEADERS, timeout=30)
                    if ex_resp.status_code == 200:
                        folder = os.path.join(BASE_DIR, energy_type)
                        os.makedirs(folder, exist_ok=True)

                        safe_name = re.sub(r'[^\w\-]', '_', company)[:30]
                        filename = f"sec_{safe_name}_{accession[:10]}.html"
                        filepath = os.path.join(folder, filename)

                        with open(filepath, 'w') as f:
                            f.write(ex_resp.text)

                        print(f"  Downloaded: {filename}")
                        return filepath

        time.sleep(0.5)

    except Exception as e:
        print(f"  Error downloading exhibit: {e}")

    return None

def search_india_cerc_renewable():
    """Search India CERC for solar and wind tariff orders."""
    results = []

    # CERC renewable energy orders
    renewable_keywords = [
        ("solar", "solar"),
        ("wind", "wind"),
        ("small hydro", "hydro"),
        ("biomass", "biomass")
    ]

    print("\nSearching India CERC for renewable energy tariff orders...")

    base_url = "https://cercind.gov.in/orders.html"
    try:
        resp = requests.get(base_url, headers=HEADERS, timeout=30)
        if resp.status_code == 200:
            # Parse for renewable energy related orders
            for keyword, energy_type in renewable_keywords:
                if keyword.lower() in resp.text.lower():
                    results.append({
                        "source": "CERC India",
                        "type": energy_type,
                        "description": f"CERC {keyword} tariff determination orders"
                    })
    except Exception as e:
        print(f"  Error: {e}")

    return results


def main():
    print("=" * 60)
    print("PPA ORGANIZATION BY ENERGY TYPE")
    print("=" * 60)

    # Step 1: Organize existing files
    print("\n[1/4] Organizing existing 161 files by energy type...")
    counts = organize_existing_files()

    # Step 2: Download renewable PPA templates
    print("\n[2/4] Downloading renewable energy PPA templates...")
    templates = download_renewable_ppas()
    print(f"  Downloaded {len(templates)} renewable PPA templates")

    # Step 3: Search SEC for all energy types
    print("\n[3/4] Searching SEC EDGAR for PPAs across all energy types...")
    sec_results = search_sec_all_energy()
    print(f"  Found {len(sec_results)} SEC filings")

    # Download SEC exhibits
    downloaded_sec = 0
    for result in sec_results[:15]:  # Limit downloads
        path = download_sec_exhibit(
            result.get("cik"),
            result.get("accession"),
            result.get("energy_type"),
            result.get("company")
        )
        if path:
            downloaded_sec += 1

    print(f"  Downloaded {downloaded_sec} SEC exhibits")

    # Step 4: Final summary
    print("\n[4/4] Final folder summary...")
    print("\n" + "=" * 60)
    print("FINAL ORGANIZATION BY ENERGY TYPE")
    print("=" * 60)

    for energy_type in list(ENERGY_TYPES.keys()) + ["other"]:
        folder = os.path.join(BASE_DIR, energy_type)
        if os.path.exists(folder):
            files = [f for f in os.listdir(folder) if os.path.isfile(os.path.join(folder, f))]
            print(f"\n{energy_type.upper()}: {len(files)} files")
            for f in files[:5]:
                print(f"  - {f}")
            if len(files) > 5:
                print(f"  ... and {len(files) - 5} more")

    # Save summary
    summary = {
        "organization_counts": counts,
        "templates_downloaded": len(templates),
        "sec_filings_found": len(sec_results),
        "sec_exhibits_downloaded": downloaded_sec,
        "folders": {}
    }

    for energy_type in list(ENERGY_TYPES.keys()) + ["other"]:
        folder = os.path.join(BASE_DIR, energy_type)
        if os.path.exists(folder):
            files = os.listdir(folder)
            summary["folders"][energy_type] = {
                "count": len(files),
                "files": files
            }

    summary_path = os.path.join(BASE_DIR, "energy_type_summary.json")
    with open(summary_path, 'w') as f:
        json.dump(summary, f, indent=2)

    print(f"\n\nSummary saved to: {summary_path}")


if __name__ == "__main__":
    main()
