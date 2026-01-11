"""
FERC eLibrary Scraper for PPA Finding Engine

Searches FERC eLibrary for Power Purchase Agreement documents,
rate schedules, and contracts filed under Electric Rate (ER)
and Electric (EL) dockets.
"""

import logging
import re
from datetime import datetime
from typing import Generator
from urllib.parse import urlencode

from bs4 import BeautifulSoup

from .base_scraper import BaseScraper, PPADocument, SearchResult

logger = logging.getLogger(__name__)


class FERCScraper(BaseScraper):
    """
    Scraper for FERC eLibrary.

    FERC (Federal Energy Regulatory Commission) maintains a public
    eLibrary of all filings, including Power Purchase Agreements
    and rate schedules.
    """

    ELIBRARY_BASE = "https://elibrary.ferc.gov"
    SEARCH_URL = "https://elibrary.ferc.gov/eLibrary/search"
    ADVANCED_SEARCH = "https://elibrary.ferc.gov/eLibrary/advancedsearch"

    def __init__(self, config_path: str = "config/sources.yaml", data_dir: str = "data"):
        super().__init__("ferc_elibrary", config_path, data_dir)

    def search(
        self,
        query: str,
        docket_type: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        max_pages: int = 10,
        **kwargs,
    ) -> Generator[SearchResult, None, None]:
        """
        Search FERC eLibrary.

        Args:
            query: Search keywords
            docket_type: Filter by docket type (ER, EL, etc.)
            date_from: Start date (MM/DD/YYYY)
            date_to: End date (MM/DD/YYYY)
            max_pages: Maximum number of result pages to fetch

        Yields:
            SearchResult objects
        """
        # FERC uses a complex search form
        # We'll use the basic text search

        params = {
            "q": query,
            "docket": docket_type or "",
            "dateFiled_from": date_from or "",
            "dateFiled_to": date_to or "",
            "pageSize": 50,
            "page": 1,
        }

        for page in range(1, max_pages + 1):
            params["page"] = page
            logger.info(f"Fetching FERC results page {page}")

            try:
                response = self._make_request(
                    self.SEARCH_URL,
                    params=params,
                )
                soup = BeautifulSoup(response.text, "lxml")

                # Parse search results
                results_found = False
                for result in self._parse_results_page(soup):
                    results_found = True
                    yield result

                if not results_found:
                    logger.info(f"No more results after page {page}")
                    break

                self.stats["searches_performed"] += 1

            except Exception as e:
                logger.error(f"Error on page {page}: {e}")
                self.stats["errors"] += 1
                break

    def _parse_results_page(
        self,
        soup: BeautifulSoup,
    ) -> Generator[SearchResult, None, None]:
        """Parse a FERC search results page."""
        # FERC results are typically in a table or list format
        # The exact structure may vary

        # Try table format
        for row in soup.select("table.results tr, .search-result"):
            try:
                # Extract title and link
                title_elem = row.select_one("a.document-title, td a, .title a")
                if not title_elem:
                    continue

                title = title_elem.get_text(strip=True)
                url = title_elem.get("href", "")
                if url and not url.startswith("http"):
                    url = f"{self.ELIBRARY_BASE}{url}"

                # Extract other metadata
                docket = ""
                date_filed = ""
                doc_type = ""

                docket_elem = row.select_one(".docket, td.docket")
                if docket_elem:
                    docket = docket_elem.get_text(strip=True)

                date_elem = row.select_one(".date-filed, td.date")
                if date_elem:
                    date_filed = date_elem.get_text(strip=True)

                type_elem = row.select_one(".doc-type, td.type")
                if type_elem:
                    doc_type = type_elem.get_text(strip=True)

                # Extract snippet/description
                snippet_elem = row.select_one(".description, .snippet, td.desc")
                snippet = snippet_elem.get_text(strip=True) if snippet_elem else ""

                yield SearchResult(
                    title=title,
                    url=url,
                    snippet=snippet,
                    date=date_filed,
                    metadata={
                        "docket": docket,
                        "document_type": doc_type,
                    },
                )

            except Exception as e:
                logger.debug(f"Error parsing row: {e}")
                continue

        # Try alternate list format
        for item in soup.select(".search-item, .result-item"):
            try:
                link = item.select_one("a")
                if not link:
                    continue

                yield SearchResult(
                    title=link.get_text(strip=True),
                    url=self.resolve_url(link.get("href", "")),
                    snippet=item.get_text(strip=True)[:200],
                )
            except Exception as e:
                logger.debug(f"Error parsing item: {e}")

    def search_by_docket(
        self,
        docket_number: str,
    ) -> Generator[SearchResult, None, None]:
        """
        Search for documents in a specific docket.

        Args:
            docket_number: FERC docket number (e.g., "ER20-1234")

        Yields:
            SearchResult objects
        """
        params = {
            "docket": docket_number,
            "pageSize": 100,
        }

        response = self._make_request(self.SEARCH_URL, params=params)
        soup = BeautifulSoup(response.text, "lxml")

        yield from self._parse_results_page(soup)

    def extract_documents(
        self,
        search_result: SearchResult,
    ) -> Generator[PPADocument, None, None]:
        """
        Extract document files from a FERC filing.

        A single filing may contain multiple documents (PDF, DOC, etc.).
        """
        # Fetch the document detail page
        try:
            response = self._make_request(search_result.url)
            soup = BeautifulSoup(response.text, "lxml")
        except Exception as e:
            logger.error(f"Error fetching {search_result.url}: {e}")
            return

        # Look for downloadable files
        # FERC typically provides PDF downloads

        ppa_indicators = [
            "power purchase",
            "ppa",
            "rate schedule",
            "generation agreement",
            "wholesale",
            "interconnection",
        ]

        coal_indicators = [
            "coal",
            "thermal",
            "baseload",
            "fossil",
            "steam",
        ]

        # Find document links
        for link in soup.select("a[href*='.pdf'], a[href*='.doc'], a[href*='/document']"):
            href = link.get("href", "")
            text = link.get_text(strip=True).lower()

            # Check if likely to be PPA-related
            title_lower = search_result.title.lower()
            is_ppa_related = any(ind in title_lower or ind in text for ind in ppa_indicators)
            has_coal = any(ind in title_lower or ind in text for ind in coal_indicators)

            if not href:
                continue

            # Resolve URL
            download_url = href if href.startswith("http") else f"{self.ELIBRARY_BASE}{href}"

            # Determine file type
            if ".pdf" in download_url.lower():
                file_type = "pdf"
            elif ".doc" in download_url.lower():
                file_type = "doc"
            else:
                file_type = "unknown"

            # Determine document type
            if "rate schedule" in title_lower:
                doc_type = "rate_schedule"
            elif "ppa" in title_lower or "power purchase" in title_lower:
                doc_type = "PPA"
            elif "amendment" in title_lower:
                doc_type = "amendment"
            else:
                doc_type = "filing"

            yield PPADocument(
                source="FERC eLibrary",
                source_url=search_result.url,
                title=search_result.title,
                download_url=download_url,
                file_type=file_type,
                document_type=doc_type,
                country="US",
                date_filed=search_result.date,
                metadata={
                    "docket": search_result.metadata.get("docket", ""),
                    "is_ppa_related": is_ppa_related,
                    "has_coal_indicator": has_coal,
                    "ferc_doc_type": search_result.metadata.get("document_type", ""),
                },
            )

    def download_document(self, document: PPADocument) -> bytes | None:
        """Download a document from FERC."""
        try:
            response = self._make_request(document.download_url)

            # Check content type
            content_type = response.headers.get("content-type", "")
            if "pdf" in content_type:
                document.file_type = "pdf"
            elif "word" in content_type or "msword" in content_type:
                document.file_type = "doc"

            return response.content

        except Exception as e:
            logger.error(f"Failed to download {document.download_url}: {e}")
            return None

    def search_coal_ppas(
        self,
        date_from: str | None = None,
        date_to: str | None = None,
        max_results: int | None = None,
    ) -> list[PPADocument]:
        """
        Targeted search for coal-related PPAs.

        Combines multiple search strategies to find coal PPAs.
        """
        queries = [
            "power purchase agreement coal",
            "coal-fired generation agreement",
            "thermal power purchase",
            "baseload generation rate schedule",
            "coal plant wholesale",
        ]

        collected: list[PPADocument] = []
        seen_urls: set[str] = set()

        for query in queries:
            logger.info(f"Searching: {query}")

            for result in self.search(query, date_from=date_from, date_to=date_to):
                for doc in self.extract_documents(result):
                    if doc.download_url in seen_urls:
                        continue

                    seen_urls.add(doc.download_url)

                    if max_results and len(collected) >= max_results:
                        return collected

                    # Download and save
                    content = self.download_document(doc)
                    if content:
                        self._save_document(doc, content)
                        self._save_metadata(doc)
                        collected.append(doc)

        return collected


def main():
    """Example usage of FERC scraper."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    with FERCScraper() as scraper:
        # Search for coal PPAs
        documents = scraper.search_coal_ppas(max_results=20)

        print(f"\nCollected {len(documents)} documents")
        print(f"Stats: {scraper.stats}")

        for doc in documents[:5]:
            print(f"  - {doc.title[:60]}... ({doc.file_type})")


if __name__ == "__main__":
    main()
