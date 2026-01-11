# PPA (Power Purchase Agreement) Finding Engine

## Project Overview
This project collects and organizes Power Purchase Agreement (PPA) documents from various sources worldwide. PPAs are contracts between electricity generators and purchasers that define terms for buying/selling power.

## Directory Structure

```
/Users/roo/PPA/
├── data/
│   ├── actual_ppas/          # 9 complete full PPA contracts
│   ├── ppa_sections/         # 192 PPA sections organized by energy type
│   │   ├── coal/             # 14 files - India CERC thermal tariff orders
│   │   ├── gas/              # 5 files - India CERC gas power tariffs
│   │   ├── hydro/            # 12 files - Hydro tariffs + SEC filings
│   │   ├── nuclear/          # 3 files - Nuclear PPAs + references
│   │   ├── solar/            # 11 files - SEC solar PPA filings
│   │   ├── wind/             # 9 files - SEC wind PPA filings
│   │   ├── transmission/     # 71 files - Transmission tariffs
│   │   └── other/            # 67 files - Misc regulatory filings
│   ├── fossil_ppas/          # Copies of coal + gas PPAs for easy access
│   │   ├── coal/             # 14 files
│   │   └── gas/              # 5 files
│   └── reports/
│       ├── ppa_1000_collection.json   # Full catalog of 1007 PPA references
│       └── ppa_1000_catalog.csv       # CSV version for browsing
├── venv/                     # Python virtual environment
└── *.py                      # Search/download scripts
```

## Key Files

### Full PPA Contracts (`data/actual_ppas/`)
- `wb_Vietnam_Coal_Fired_Power_Plant_PPA__Samp.pdf` - Complete BOT coal PPA (1.4 MB)
- `wb_Understanding_Power_Purchase_Agreements_.pdf` - World Bank PPA guide (9.8 MB)
- `wb_Annotated_Power_Purchase_Agreement_Templ.pdf` - Annotated template
- `wb_World_Bank_PPA_Template__English_.doc` - Standard WB template
- `sec_Pacificorp_Power_Purchase_Agreement__Lar.html` - PacifiCorp PPA
- `sec_Dominion_Master_Power_Purchase_and_Sale_.html` - Dominion master PPA
- `sec_Appalachian_Power_8K_2014.html` - Appalachian Power
- `sec_Tucson_Electric_Gila_Tolling_PPA.html` - Gila River tolling
- `sec_Electric_Energy_Inc_Power_Supply_Agreeme.html` - Joppa coal station

### PPA Catalog (`data/reports/`)
- `ppa_1000_collection.json` - 1007 PPA entries with metadata:
  - owner, buyer, capacity_mw, fuel_type, term_years
  - plant_status, country, region, source, url
- `ppa_1000_catalog.csv` - Same data in CSV format

## Data Sources
1. **SEC EDGAR** - US utility 8-K, 10-K, 10-Q filings with PPA exhibits
2. **India CERC** - Central Electricity Regulatory Commission tariff orders
3. **World Bank PPP Library** - PPA templates and guides
4. **Global Energy Monitor** - Coal plant database references

## Scripts
- `ppa_1000_search.py` - Main comprehensive search (141 utilities, 350+ coal plants)
- `ppa_additional.py` - Additional sources (197 more plants, state PUCs)
- `ppa_final_push.py` - Final push to reach 1000+ PPAs
- `organize_by_energy.py` - Organizes files by energy type
- `sec_search_download.py` - SEC full-text search and download
- `download_renewables.py` - Renewable energy PPA downloads
- `get_known_ppas.py` - Download specific known PPA filings

## Key Statistics
- **Total PPA References:** 1,007 (in catalog)
- **Downloaded Documents:** 192 PPA sections + 9 full PPAs
- **Force Majeure Clauses:** 4 documents contain force majeure provisions
  - Best example: `wind/sec_Otter_Tail_Corp___OT_10-Q_2013-05-10.html` (Article 9)

## Energy Type Breakdown
| Type | Count | Description |
|------|-------|-------------|
| Coal | 14 | India thermal power stations |
| Gas | 5 | India gas power stations |
| Hydro | 12 | India + US hydro |
| Nuclear | 3 | US nuclear (PSEG, etc.) |
| Solar | 11 | US utility solar PPAs |
| Wind | 9 | US wind PPAs |
| Transmission | 71 | Grid transmission tariffs |
| Other | 67 | Misc regulatory filings |

## Common Tasks
- **Find PPAs by energy type:** Check `data/ppa_sections/{type}/`
- **Get full contracts:** Check `data/actual_ppas/`
- **Search for specific clauses:** Use grep on the ppa_sections folder
- **Browse all references:** Open `data/reports/ppa_1000_catalog.csv`

## Notes
- SEC EDGAR requires proper User-Agent header: `"PPA-Research academic@university.edu"`
- India CERC may have connection issues - use try/except with timeouts
- Most "PPAs" in the catalog are references/metadata; actual downloaded contracts are in actual_ppas/
- Coal/gas PPAs are primarily from India CERC regulatory filings
- Solar/wind PPAs are primarily from US SEC filings
