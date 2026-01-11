"""
SEC EDGAR Scraper for PPA Finding Engine

Searches SEC EDGAR for Power Purchase Agreement documents filed
as exhibits (typically Exhibit 10 - Material Contracts) in 10-K,
10-Q, and 8-K filings from utility companies.
"""

import logging
import re
from typing import Any, Generator
from urllib.parse import urlencode

from bs4 import BeautifulSoup

from .base_scraper import BaseScraper, PPADocument, SearchResult

logger = logging.getLogger(__name__)


class SECEdgarScraper(BaseScraper):
    """
    Scraper for SEC EDGAR database.

    SEC provides a full-text search API and structured filing access.
    Rate limit: 10 requests per second (we use 0.5 to be respectful).
    """

    EDGAR_SEARCH_API = "https://efts.sec.gov/LATEST/search-index"
    EDGAR_FULL_TEXT = "https://www.sec.gov/cgi-bin/srch-ia"
    EDGAR_BASE = "https://www.sec.gov"

    # Utility sector SIC codes
    UTILITY_SIC_CODES = [
        "4911",  # Electric Services
        "4931",  # Electric and Other Services Combined
        "4932",  # Gas and Other Services Combined
        "4939",  # Combination Utilities, NEC
    ]

    def __init__(self, config_path: str = "config/sources.yaml", data_dir: str = "data"):
        super().__init__("sec_edgar", config_path, data_dir)

        # Additional headers for SEC
        self.client.headers.update({
            "Accept": "application/json, text/html, */*",
            "Accept-Language": "en-US,en;q=0.9",
        })

    def search(
        self,
        query: str,
        form_types: list[str] | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        **kwargs,
    ) -> Generator[SearchResult, None, None]:
        """
        Search SEC EDGAR full-text search.

        Args:
            query: Search query (e.g., "power purchase agreement" AND coal)
            form_types: List of form types (10-K, 10-Q, 8-K, etc.)
            date_from: Start date (YYYY-MM-DD)
            date_to: End date (YYYY-MM-DD)

        Yields:
            SearchResult objects
        """
        if form_types is None:
            form_types = self.source_config.get("search_params", {}).get(
                "form_types", ["10-K", "10-Q", "8-K"]
            )

        # Build search URL
        # SEC EDGAR full-text search endpoint
        search_url = f"{self.EDGAR_BASE}/cgi-bin/srch-ia"

        params = {
            "text": query,
            "first": 1,
            "last": 100,
        }

        # Add form type filter
        if form_types:
            params["forms"] = ",".join(form_types)

        try:
            # Use the newer EDGAR search interface
            api_url = "https://efts.sec.gov/LATEST/search-index"
            search_payload = {
                "q": query,
                "dateRange": "custom",
                "startdt": date_from or "1990-01-01",
                "enddt": date_to or "2025-12-31",
                "forms": form_types,
            }

            response = self._make_request(
                api_url,
                method="POST",
                json=search_payload,
            )

            # Parse JSON response
            data = response.json()
            hits = data.get("hits", {}).get("hits", [])

            for hit in hits:
                source = hit.get("_source", {})

                result = SearchResult(
                    title=source.get("display_names", ["Unknown"])[0],
                    url=f"{self.EDGAR_BASE}/cgi-bin/browse-edgar?action=getcompany&CIK={source.get('ciks', [''])[0]}",
                    snippet=source.get("file_description", ""),
                    date=source.get("file_date", ""),
                    metadata={
                        "cik": source.get("ciks", []),
                        "form_type": source.get("form", ""),
                        "accession_number": source.get("adsh", ""),
                        "company_name": source.get("display_names", []),
                    },
                )

                self.stats["searches_performed"] += 1
                yield result

        except Exception as e:
            logger.warning(f"API search failed, falling back to HTML search: {e}")
            yield from self._search_html(query, form_types)

    def _search_html(
        self,
        query: str,
        form_types: list[str],
    ) -> Generator[SearchResult, None, None]:
        """Fallback HTML-based search."""
        # Build search URL for web interface
        search_url = "https://www.sec.gov/cgi-bin/srch-ia"
        params = {
            "text": query,
            "first": 1,
            "last": 40,
        }

        response = self._make_request(search_url, params=params)
        soup = BeautifulSoup(response.text, "lxml")

        # Parse search results table
        for row in soup.select("table tr"):
            cells = row.find_all("td")
            if len(cells) >= 4:
                link = cells[0].find("a")
                if link:
                    yield SearchResult(
                        title=link.get_text(strip=True),
                        url=self.resolve_url(link.get("href", "")),
                        snippet=cells[2].get_text(strip=True) if len(cells) > 2 else "",
                        date=cells[3].get_text(strip=True) if len(cells) > 3 else "",
                    )

    def search_by_company(
        self,
        cik: str,
        form_types: list[str] | None = None,
    ) -> Generator[SearchResult, None, None]:
        """
        Search filings for a specific company by CIK.

        Args:
            cik: Company CIK number
            form_types: List of form types to filter

        Yields:
            SearchResult objects
        """
        if form_types is None:
            form_types = ["10-K", "10-Q", "8-K"]

        # Pad CIK to 10 digits
        cik = cik.zfill(10)

        # Build company filings URL
        base_url = f"{self.EDGAR_BASE}/cgi-bin/browse-edgar"
        params = {
            "action": "getcompany",
            "CIK": cik,
            "type": ",".join(form_types),
            "dateb": "",
            "owner": "include",
            "count": 100,
            "output": "atom",
        }

        response = self._make_request(base_url, params=params)

        # Parse Atom feed
        soup = BeautifulSoup(response.text, "lxml-xml")

        for entry in soup.find_all("entry"):
            title = entry.find("title")
            link = entry.find("link")
            updated = entry.find("updated")
            summary = entry.find("summary")

            if title and link:
                yield SearchResult(
                    title=title.get_text(strip=True),
                    url=link.get("href", ""),
                    snippet=summary.get_text(strip=True) if summary else "",
                    date=updated.get_text(strip=True)[:10] if updated else "",
                    metadata={"cik": cik},
                )

    def extract_documents(
        self,
        search_result: SearchResult,
    ) -> Generator[PPADocument, None, None]:
        """
        Extract PPA-related exhibits from a filing.

        Looks for Exhibit 10.x (Material Contracts) that contain
        PPA-related keywords.
        """
        # Get the filing index page
        filing_url = search_result.url

        # Handle different URL formats
        if "/Archives/edgar/data/" in filing_url:
            index_url = filing_url
        else:
            # Need to navigate to filing index
            response = self._make_request(filing_url)
            soup = BeautifulSoup(response.text, "lxml")

            # Find link to filing documents
            doc_link = soup.find("a", string=re.compile(r"Documents", re.I))
            if doc_link:
                index_url = self.resolve_url(doc_link.get("href", ""))
            else:
                return

        # Fetch filing index
        response = self._make_request(index_url)
        soup = BeautifulSoup(response.text, "lxml")

        # Look for exhibits
        ppa_keywords = [
            "power purchase",
            "ppa",
            "generation agreement",
            "electricity purchase",
            "offtake",
            "power supply",
        ]

        for row in soup.select("table tr"):
            cells = row.find_all("td")
            if len(cells) < 3:
                continue

            # Get document description
            doc_type = cells[0].get_text(strip=True).lower() if cells else ""
            doc_desc = cells[1].get_text(strip=True).lower() if len(cells) > 1 else ""
            doc_link = cells[2].find("a") if len(cells) > 2 else None

            # Check if it's a material contract (EX-10)
            is_exhibit_10 = "ex-10" in doc_type or "exhibit 10" in doc_type

            # Check for PPA keywords in description
            has_ppa_keyword = any(kw in doc_desc for kw in ppa_keywords)

            # Also check for coal/thermal keywords
            coal_keywords = ["coal", "thermal", "baseload", "generation"]
            has_coal_keyword = any(kw in doc_desc for kw in coal_keywords)

            if doc_link and (is_exhibit_10 or has_ppa_keyword):
                doc_url = self.resolve_url(doc_link.get("href", ""))

                # Determine file type
                file_type = "pdf" if doc_url.endswith(".pdf") else "htm"

                yield PPADocument(
                    source="SEC EDGAR",
                    source_url=index_url,
                    title=doc_desc or doc_type,
                    download_url=doc_url,
                    file_type=file_type,
                    document_type="PPA" if has_ppa_keyword else "exhibit",
                    country="US",
                    metadata={
                        "exhibit_type": doc_type,
                        "filing_date": search_result.date,
                        "cik": search_result.metadata.get("cik", ""),
                        "has_coal_keyword": has_coal_keyword,
                    },
                )

    def download_document(self, document: PPADocument) -> bytes | None:
        """Download document from SEC EDGAR."""
        try:
            response = self._make_request(document.download_url)
            return response.content
        except Exception as e:
            logger.error(f"Failed to download {document.download_url}: {e}")
            return None

    def run_targeted_search(self, max_results: int | None = None) -> list[PPADocument]:
        """
        Run targeted search on known utility companies.

        Searches major utility companies for PPA-related filings.
        """
        target_companies = self.source_config.get("target_companies", [])
        collected: list[PPADocument] = []

        for company in target_companies:
            cik = company.get("cik", "")
            name = company.get("name", "Unknown")

            logger.info(f"Searching filings for: {name} (CIK: {cik})")

            try:
                for result in self.search_by_company(cik):
                    for document in self.extract_documents(result):
                        if max_results and len(collected) >= max_results:
                            return collected

                        content = self.download_document(document)
                        if content:
                            document.compute_hash(content)
                            self._save_document(document, content)
                            self._save_metadata(document)
                            collected.append(document)

            except Exception as e:
                logger.error(f"Error searching {name}: {e}")
                self.stats["errors"] += 1

        return collected


def main():
    """Example usage of SEC EDGAR scraper."""
    import sys

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    with SECEdgarScraper() as scraper:
        # Option 1: General search
        documents = scraper.run(
            queries=['"power purchase agreement" AND coal'],
            max_results=10,
        )

        # Option 2: Targeted company search
        # documents = scraper.run_targeted_search(max_results=50)

        print(f"\nCollected {len(documents)} documents")
        print(f"Stats: {scraper.stats}")


if __name__ == "__main__":
    main()
