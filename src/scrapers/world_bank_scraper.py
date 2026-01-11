"""
World Bank PPP Library Scraper for PPA Finding Engine

Searches the World Bank's Public-Private Partnership Library
for Power Purchase Agreement templates and project documents.
"""

import logging
from typing import Generator
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base_scraper import BaseScraper, PPADocument, SearchResult

logger = logging.getLogger(__name__)


class WorldBankScraper(BaseScraper):
    """
    Scraper for World Bank PPP Library and IFC Disclosure.

    The World Bank publishes sample PPAs, project documents,
    and templates that can be valuable references.
    """

    PPP_BASE = "https://ppp.worldbank.org"
    PPP_LIBRARY = "https://ppp.worldbank.org/public-private-partnership/library"
    IFC_DISCLOSURE = "https://disclosures.ifc.org"

    def __init__(self, config_path: str = "config/sources.yaml", data_dir: str = "data"):
        super().__init__("world_bank_ppp", config_path, data_dir)

    def search(
        self,
        query: str,
        sector: str = "Energy",
        max_pages: int = 5,
        **kwargs,
    ) -> Generator[SearchResult, None, None]:
        """
        Search World Bank PPP Library.

        Args:
            query: Search keywords
            sector: Filter by sector (Energy, Power, etc.)
            max_pages: Maximum pages to fetch

        Yields:
            SearchResult objects
        """
        # Build search URL
        search_url = f"{self.PPP_LIBRARY}"
        params = {
            "search_api_fulltext": query,
            "sector": sector,
            "page": 0,
        }

        for page in range(max_pages):
            params["page"] = page
            logger.info(f"Fetching World Bank PPP Library page {page + 1}")

            try:
                response = self._make_request(search_url, params=params)
                soup = BeautifulSoup(response.text, "lxml")

                results_found = False
                for result in self._parse_library_page(soup):
                    results_found = True
                    yield result

                if not results_found:
                    break

                self.stats["searches_performed"] += 1

            except Exception as e:
                logger.error(f"Error on page {page}: {e}")
                break

    def _parse_library_page(
        self,
        soup: BeautifulSoup,
    ) -> Generator[SearchResult, None, None]:
        """Parse World Bank PPP library results page."""
        # Find library items
        for item in soup.select(".views-row, .library-item, article"):
            try:
                # Find title and link
                title_elem = item.select_one("h2 a, h3 a, .title a, a.node-title")
                if not title_elem:
                    continue

                title = title_elem.get_text(strip=True)
                url = title_elem.get("href", "")

                if url and not url.startswith("http"):
                    url = urljoin(self.PPP_BASE, url)

                # Extract description
                desc_elem = item.select_one(".field-summary, .description, .body, p")
                description = desc_elem.get_text(strip=True)[:300] if desc_elem else ""

                # Extract metadata
                sector_elem = item.select_one(".field-sector, .sector")
                sector = sector_elem.get_text(strip=True) if sector_elem else ""

                country_elem = item.select_one(".field-country, .country")
                country = country_elem.get_text(strip=True) if country_elem else ""

                yield SearchResult(
                    title=title,
                    url=url,
                    snippet=description,
                    metadata={
                        "sector": sector,
                        "country": country,
                        "source": "World Bank PPP Library",
                    },
                )

            except Exception as e:
                logger.debug(f"Error parsing item: {e}")

    def search_energy_ppas(self) -> Generator[SearchResult, None, None]:
        """
        Search specifically for energy sector PPAs.

        Combines multiple relevant search terms.
        """
        search_terms = [
            "power purchase agreement",
            "PPA",
            "generation agreement",
            "electricity purchase",
            "thermal power",
            "coal power",
        ]

        seen_urls = set()

        for term in search_terms:
            for result in self.search(term, sector="Energy"):
                if result.url not in seen_urls:
                    seen_urls.add(result.url)
                    yield result

    def extract_documents(
        self,
        search_result: SearchResult,
    ) -> Generator[PPADocument, None, None]:
        """
        Extract downloadable documents from a library page.
        """
        try:
            response = self._make_request(search_result.url)
            soup = BeautifulSoup(response.text, "lxml")
        except Exception as e:
            logger.error(f"Error fetching {search_result.url}: {e}")
            return

        # Look for download links
        for link in soup.select(
            "a[href$='.pdf'], a[href$='.doc'], a[href$='.docx'], "
            "a.file-download, a.attachment, .field-files a"
        ):
            href = link.get("href", "")
            if not href:
                continue

            # Resolve URL
            download_url = href if href.startswith("http") else urljoin(self.PPP_BASE, href)

            # Get file type
            if ".pdf" in href.lower():
                file_type = "pdf"
            elif ".doc" in href.lower():
                file_type = "doc"
            else:
                file_type = "unknown"

            # Determine document type from title
            title_lower = search_result.title.lower()
            if "template" in title_lower or "sample" in title_lower:
                doc_type = "template"
            elif "ppa" in title_lower or "power purchase" in title_lower:
                doc_type = "PPA"
            else:
                doc_type = "project_document"

            # Determine country
            country = search_result.metadata.get("country", "INTL")

            yield PPADocument(
                source="World Bank PPP Library",
                source_url=search_result.url,
                title=f"{search_result.title} - {link.get_text(strip=True) or 'Document'}",
                download_url=download_url,
                file_type=file_type,
                document_type=doc_type,
                country=country if country else "INTL",
                metadata={
                    "sector": search_result.metadata.get("sector", ""),
                    "original_title": search_result.title,
                },
            )

    def download_document(self, document: PPADocument) -> bytes | None:
        """Download document from World Bank."""
        try:
            response = self._make_request(document.download_url)
            return response.content
        except Exception as e:
            logger.error(f"Failed to download {document.download_url}: {e}")
            return None

    def scrape_known_ppas(self) -> list[PPADocument]:
        """
        Scrape known PPA documents from World Bank.

        These are direct links to known sample PPAs.
        """
        known_documents = [
            {
                "title": "Vietnam Coal-Fired Power Plant BOT PPA",
                "url": "https://ppp.worldbank.org/public-private-partnership/library/power-purchase-agreement-ppa-example-1",
                "description": "Sample PPA for large-scale coal-fired power plant in Vietnam",
            },
            {
                "title": "Pacificorp Large Scale Power Plant PPA",
                "url": "https://ppp.worldbank.org/public-private-partnership/library/power-purchase-agreement-ppa-example-1",
                "description": "Draft PPA for power plants over 1000kW",
            },
        ]

        collected = []

        for doc_info in known_documents:
            result = SearchResult(
                title=doc_info["title"],
                url=doc_info["url"],
                snippet=doc_info["description"],
                metadata={"source": "known_document"},
            )

            for doc in self.extract_documents(result):
                content = self.download_document(doc)
                if content:
                    self._save_document(doc, content)
                    self._save_metadata(doc)
                    collected.append(doc)

        return collected


def main():
    """Example usage of World Bank scraper."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    with WorldBankScraper() as scraper:
        # Search for energy PPAs
        documents = scraper.run(
            queries=["power purchase agreement", "coal power"],
            max_results=20,
        )

        print(f"\nCollected {len(documents)} documents")
        print(f"Stats: {scraper.stats}")

        for doc in documents[:5]:
            print(f"  - {doc.title[:60]}... ({doc.country})")


if __name__ == "__main__":
    main()
