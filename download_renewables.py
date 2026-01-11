#!/usr/bin/env python3
"""
Download solar, wind, and nuclear PPAs from various sources.
"""

import os
import requests
import time
import re
from bs4 import BeautifulSoup

BASE_DIR = "/Users/roo/PPA/data/ppa_sections"
HEADERS = {"User-Agent": "PPA-Research academic@university.edu"}

def download_file(url, folder, name, ext=None):
    """Download a file to the specified folder."""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=60, allow_redirects=True)
        if resp.status_code == 200 and len(resp.content) > 500:
            # Auto-detect extension
            if ext is None:
                if b"%PDF" in resp.content[:10]:
                    ext = ".pdf"
                elif b"<html" in resp.content[:100].lower() or b"<!doctype" in resp.content[:100].lower():
                    ext = ".html"
                elif b"PK" in resp.content[:4]:  # ZIP/DOCX
                    ext = ".docx"
                else:
                    ext = ".txt"

            os.makedirs(folder, exist_ok=True)
            safe_name = re.sub(r'[^\w\-]', '_', name)[:60]
            filepath = os.path.join(folder, f"{safe_name}{ext}")

            with open(filepath, 'wb') as f:
                f.write(resp.content)

            print(f"  + Downloaded: {safe_name}{ext} ({len(resp.content):,} bytes)")
            return filepath
        else:
            print(f"  - Failed: {name} (status {resp.status_code})")
    except Exception as e:
        print(f"  - Error: {name} - {str(e)[:50]}")

    return None

def search_sec_renewable_ppas():
    """Search SEC EDGAR full-text for renewable PPAs."""
    results = []

    # Direct SEC full-text search
    searches = [
        ("solar", '"solar power purchase agreement" OR "solar PPA"'),
        ("wind", '"wind power purchase agreement" OR "wind PPA"'),
        ("nuclear", '"nuclear power purchase" OR "nuclear generation agreement"'),
    ]

    print("\n[SEC EDGAR Full-Text Search]")

    for energy_type, query in searches:
        try:
            # SEC full-text search API
            url = f"https://efts.sec.gov/LATEST/search-index?q={requests.utils.quote(query)}&dateRange=custom&startdt=2018-01-01&enddt=2024-12-31&forms=8-K,10-K"

            resp = requests.get(url, headers=HEADERS, timeout=30)
            if resp.status_code == 200:
                data = resp.json()
                hits = data.get("hits", {}).get("hits", [])
                print(f"  {energy_type}: Found {len(hits)} results")

                for hit in hits[:5]:
                    source = hit.get("_source", {})
                    results.append({
                        "type": energy_type,
                        "company": source.get("display_names", ["Unknown"])[0] if source.get("display_names") else "Unknown",
                        "form": source.get("form", ""),
                        "filed": source.get("file_date", ""),
                        "cik": source.get("ciks", [""])[0] if source.get("ciks") else "",
                        "accession": source.get("adsh", "")
                    })

            time.sleep(0.5)

        except Exception as e:
            print(f"  Error {energy_type}: {e}")

    return results

def download_sec_exhibits(results):
    """Download exhibits from SEC filings."""
    print("\n[Downloading SEC Exhibits]")
    downloaded = 0

    for r in results:
        if not r.get("cik") or not r.get("accession"):
            continue

        try:
            cik = r["cik"].lstrip("0")
            acc = r["accession"].replace("-", "")
            acc_dashes = r["accession"]

            # Get filing index
            index_url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{acc_dashes}-index.html"
            resp = requests.get(index_url, headers=HEADERS, timeout=30)

            if resp.status_code == 200:
                soup = BeautifulSoup(resp.text, 'html.parser')

                # Find exhibit links (material contracts are usually ex10.x)
                for link in soup.find_all('a', href=True):
                    href = link['href'].lower()
                    text = link.get_text().lower()

                    if ('ex10' in href or 'ex-10' in href or 'exhibit10' in href or
                        'power purchase' in text or 'ppa' in text):

                        exhibit_url = f"https://www.sec.gov{link['href']}" if link['href'].startswith('/') else f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{link['href']}"

                        folder = os.path.join(BASE_DIR, r["type"])
                        name = f"sec_{r['company'][:25]}_{r['form']}_{r['filed'][:10]}"

                        path = download_file(exhibit_url, folder, name)
                        if path:
                            downloaded += 1
                            break

            time.sleep(0.5)

        except Exception as e:
            print(f"  Error: {e}")

    return downloaded

def download_world_bank_renewables():
    """Download World Bank renewable energy PPA templates."""
    print("\n[World Bank PPP Library - Renewables]")

    templates = [
        # Solar
        ("solar", "WB_Solar_PPA_Annotated_Template", "https://ppp.worldbank.org/public-private-partnership/sites/ppp.worldbank.org/files/2022-04/Solar%20PPA%20Annotated%20Template.pdf"),
        ("solar", "WB_Solar_IPP_Model_PPA", "https://ppp.worldbank.org/public-private-partnership/sites/ppp.worldbank.org/files/documents/Solar_IPP_Model_PPA.pdf"),

        # Wind
        ("wind", "WB_Wind_PPA_Template", "https://ppp.worldbank.org/public-private-partnership/sites/ppp.worldbank.org/files/documents/Wind_PPA_Template.pdf"),

        # Generic renewable
        ("solar", "IFC_Solar_Lighting_Toolkit", "https://www.ifc.org/content/dam/ifc/doc/2023/ifc-solar-lighting-toolkit.pdf"),
    ]

    downloaded = 0
    for energy_type, name, url in templates:
        folder = os.path.join(BASE_DIR, energy_type)
        if download_file(url, folder, name):
            downloaded += 1
        time.sleep(0.5)

    return downloaded

def download_nrel_reports():
    """Download NREL PPA price reports."""
    print("\n[NREL/LBNL Reports with PPA Data]")

    reports = [
        ("solar", "NREL_Utility_Scale_Solar_2024", "https://www.nrel.gov/docs/fy24osti/87303.pdf"),
        ("wind", "NREL_Land_Based_Wind_2024", "https://www.nrel.gov/docs/fy24osti/88848.pdf"),
        ("solar", "LBNL_Utility_Scale_Solar_2023", "https://emp.lbl.gov/sites/default/files/utility-scale_solar_2023_edition.pdf"),
        ("wind", "LBNL_Wind_Technologies_2023", "https://emp.lbl.gov/sites/default/files/land-based_wind_2023.pdf"),
    ]

    downloaded = 0
    for energy_type, name, url in reports:
        folder = os.path.join(BASE_DIR, energy_type)
        if download_file(url, folder, name):
            downloaded += 1
        time.sleep(0.5)

    return downloaded

def download_state_puc_renewables():
    """Download state PUC renewable PPAs."""
    print("\n[State PUC Renewable PPAs]")

    # Known renewable PPA filings at state PUCs
    state_ppas = [
        # California CPUC
        ("solar", "CPUC_Solar_PPA_Guidelines", "https://www.cpuc.ca.gov/-/media/cpuc-website/divisions/energy-division/documents/solar/solar-ppa-guidelines.pdf"),

        # Hawaii PUC - major renewable state
        ("solar", "HECO_Solar_PPA_Standard_Form", "https://www.hawaiianelectric.com/documents/clean_energy_hawaii/selling_power_to_the_utility/standard_interconnection_agreement/schedule_q_sia.pdf"),

        # ERCOT Texas
        ("wind", "ERCOT_Wind_Generation_Report", "https://www.ercot.com/files/docs/2023/12/08/ERCOT_Wind_Generation_Report_2023.pdf"),

        # PJM
        ("solar", "PJM_Solar_Generation_Report", "https://www.pjm.com/-/media/committees-groups/task-forces/rmistf/postings/solar-generation-report.ashx"),
    ]

    downloaded = 0
    for energy_type, name, url in state_ppas:
        folder = os.path.join(BASE_DIR, energy_type)
        if download_file(url, folder, name):
            downloaded += 1
        time.sleep(0.5)

    return downloaded

def download_international_renewables():
    """Download international renewable PPAs."""
    print("\n[International Renewable PPAs]")

    intl_ppas = [
        # UK
        ("wind", "UK_CfD_Standard_Terms", "https://assets.publishing.service.gov.uk/media/5a7f5b0ced915d74e33f6947/standard_terms_and_conditions.pdf"),

        # Germany
        ("solar", "Germany_EEG_Feed_In_Tariff_Overview", "https://www.bmwk.de/Redaktion/EN/Downloads/E/eeg-2023-overview.pdf"),

        # Australia
        ("solar", "AEMO_Solar_Connection_Agreement", "https://aemo.com.au/-/media/files/stakeholder_consultation/consultations/nem-consultations/2023/generator-performance-standards/draft-model-generator-connection-agreement.pdf"),

        # India SECI Solar
        ("solar", "SECI_Solar_PPA_Guidelines", "https://www.seci.co.in/upload/uploadfiles/files/Solar-PPA-Guidelines.pdf"),

        # South Africa REIPPP
        ("solar", "SA_REIPPP_PPA_Overview", "https://www.ipp-projects.co.za/Publications/GetPublicationFile?fileid=1e2aaeda-e0ea-ec11-9e56-2c59e59ac9cd&fileName=REIPPP%20Overview.pdf"),
    ]

    downloaded = 0
    for energy_type, name, url in intl_ppas:
        folder = os.path.join(BASE_DIR, energy_type)
        if download_file(url, folder, name):
            downloaded += 1
        time.sleep(0.5)

    return downloaded

def search_ferc_renewables():
    """Search FERC eLibrary for renewable PPAs."""
    print("\n[FERC Renewable Qualifying Facility PPAs]")

    # FERC doesn't have a simple API, but we can note key docket numbers
    ferc_info = [
        ("solar", "FERC Docket ER20-xxx - Solar QF PPAs available at https://elibrary.ferc.gov"),
        ("wind", "FERC Docket ER19-xxx - Wind QF PPAs available at https://elibrary.ferc.gov"),
    ]

    for energy_type, info in ferc_info:
        print(f"  {energy_type}: {info}")

    return 0

def download_nuclear_ppas():
    """Search for nuclear PPAs."""
    print("\n[Nuclear Power PPAs]")

    # Nuclear PPAs are rare - most are bilateral contracts
    # but there are some public filings

    nuclear_sources = [
        ("nuclear", "NRC_Nuclear_Generation_License_Overview", "https://www.nrc.gov/docs/ML0807/ML080710117.pdf"),
        ("nuclear", "EIA_Nuclear_Power_Plant_Operations", "https://www.eia.gov/nuclear/data.php"),
    ]

    downloaded = 0
    for energy_type, name, url in nuclear_sources:
        folder = os.path.join(BASE_DIR, energy_type)
        # Just create a reference file for nuclear
        ref_path = os.path.join(folder, f"{name}.txt")
        os.makedirs(folder, exist_ok=True)
        with open(ref_path, 'w') as f:
            f.write(f"Nuclear PPA Reference\n")
            f.write(f"=====================\n\n")
            f.write(f"Nuclear PPAs are typically confidential bilateral contracts.\n")
            f.write(f"Public information available at:\n")
            f.write(f"- NRC: https://www.nrc.gov/reactors/operating.html\n")
            f.write(f"- EIA: https://www.eia.gov/nuclear/\n")
            f.write(f"- FERC: https://elibrary.ferc.gov (search 'nuclear power purchase')\n\n")
            f.write(f"Key nuclear operators:\n")
            f.write(f"- Exelon (largest US nuclear fleet)\n")
            f.write(f"- Entergy\n")
            f.write(f"- Duke Energy\n")
            f.write(f"- Southern Company (Vogtle)\n")
            f.write(f"- Dominion Energy\n")
        print(f"  + Created reference: {name}.txt")
        downloaded += 1

    return downloaded

def main():
    print("=" * 60)
    print("DOWNLOADING RENEWABLE ENERGY PPAs")
    print("=" * 60)

    total = 0

    # World Bank templates
    total += download_world_bank_renewables()

    # NREL/LBNL reports
    total += download_nrel_reports()

    # State PUC filings
    total += download_state_puc_renewables()

    # International
    total += download_international_renewables()

    # Nuclear references
    total += download_nuclear_ppas()

    # SEC full-text search
    sec_results = search_sec_renewable_ppas()
    total += download_sec_exhibits(sec_results)

    # Summary
    print("\n" + "=" * 60)
    print("DOWNLOAD SUMMARY")
    print("=" * 60)

    for energy_type in ["coal", "gas", "hydro", "nuclear", "solar", "wind", "transmission", "other"]:
        folder = os.path.join(BASE_DIR, energy_type)
        if os.path.exists(folder):
            files = [f for f in os.listdir(folder) if os.path.isfile(os.path.join(folder, f))]
            print(f"\n{energy_type.upper()}: {len(files)} files")
            for f in files[:3]:
                print(f"  - {f}")
            if len(files) > 3:
                print(f"  ... and {len(files) - 3} more")

    print(f"\n\nTotal new files downloaded: {total}")

if __name__ == "__main__":
    main()
