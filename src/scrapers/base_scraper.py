"""
Base Scraper Class for PPA Finding Engine

All source-specific scrapers inherit from this base class.
Provides common functionality for rate limiting, caching, and document handling.
"""

import hashlib
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Generator
from urllib.parse import urljoin

import httpx
import yaml
from tenacity import retry, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)


@dataclass
class PPADocument:
    """Represents a discovered PPA document."""

    source: str
    source_url: str
    title: str
    download_url: str
    file_type: str
    document_type: str = "unknown"  # PPA, amendment, exhibit, tariff_order
    country: str = ""
    state_province: str = ""
    plant_name: str = ""
    parties: list[str] = field(default_factory=list)
    date_filed: str = ""
    date_discovered: str = field(
        default_factory=lambda: datetime.now().isoformat()
    )
    metadata: dict[str, Any] = field(default_factory=dict)
    file_hash: str = ""
    local_path: str = ""

    def compute_hash(self, content: bytes) -> str:
        """Compute SHA-256 hash of document content."""
        self.file_hash = hashlib.sha256(content).hexdigest()
        return self.file_hash


@dataclass
class SearchResult:
    """Represents a search result that may contain PPA documents."""

    title: str
    url: str
    snippet: str = ""
    date: str = ""
    relevance_score: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)


class BaseScraper(ABC):
    """
    Abstract base class for all PPA scrapers.

    Subclasses must implement:
    - search(): Execute searches and yield results
    - extract_documents(): Extract document links from search results
    - download_document(): Download and save a document
    """

    def __init__(
        self,
        source_name: str,
        config_path: str = "config/sources.yaml",
        data_dir: str = "data",
    ):
        self.source_name = source_name
        self.config = self._load_config(config_path)
        self.source_config = self.config.get("sources", {}).get(source_name, {})
        self.data_dir = Path(data_dir)
        self.raw_dir = self.data_dir / "raw" / source_name
        self.metadata_dir = self.data_dir / "metadata" / source_name

        # Create directories
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        self.metadata_dir.mkdir(parents=True, exist_ok=True)

        # Rate limiting
        rate_config = self.source_config.get("rate_limit", {})
        self.requests_per_second = rate_config.get("requests_per_second", 1.0)
        self.delay_between_pages = rate_config.get("delay_between_pages", 2.0)
        self.last_request_time = 0.0

        # HTTP client
        self.client = httpx.Client(
            timeout=30.0,
            follow_redirects=True,
            headers={
                "User-Agent": "PPA-Research-Bot/1.0 (Academic Research; Contact: research@example.com)"
            },
        )

        # Statistics
        self.stats = {
            "searches_performed": 0,
            "results_found": 0,
            "documents_downloaded": 0,
            "errors": 0,
        }

    def _load_config(self, config_path: str) -> dict:
        """Load configuration from YAML file."""
        with open(config_path) as f:
            return yaml.safe_load(f)

    def _rate_limit(self) -> None:
        """Enforce rate limiting between requests."""
        elapsed = time.time() - self.last_request_time
        min_interval = 1.0 / self.requests_per_second
        if elapsed < min_interval:
            time.sleep(min_interval - elapsed)
        self.last_request_time = time.time()

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
    )
    def _make_request(
        self,
        url: str,
        method: str = "GET",
        **kwargs,
    ) -> httpx.Response:
        """Make an HTTP request with rate limiting and retries."""
        self._rate_limit()
        logger.debug(f"Requesting: {url}")

        response = self.client.request(method, url, **kwargs)
        response.raise_for_status()
        return response

    def _save_document(
        self,
        document: PPADocument,
        content: bytes,
    ) -> Path:
        """Save document content to disk."""
        # Create filename from hash and original extension
        document.compute_hash(content)
        extension = document.file_type.lower()
        if not extension.startswith("."):
            extension = f".{extension}"

        filename = f"{document.file_hash[:16]}{extension}"
        filepath = self.raw_dir / filename
        filepath.write_bytes(content)

        document.local_path = str(filepath)
        self.stats["documents_downloaded"] += 1

        logger.info(f"Saved document: {filepath}")
        return filepath

    def _save_metadata(self, document: PPADocument) -> Path:
        """Save document metadata as JSON."""
        import json

        filename = f"{document.file_hash[:16]}.json"
        filepath = self.metadata_dir / filename

        metadata = {
            "source": document.source,
            "source_url": document.source_url,
            "title": document.title,
            "download_url": document.download_url,
            "file_type": document.file_type,
            "document_type": document.document_type,
            "country": document.country,
            "state_province": document.state_province,
            "plant_name": document.plant_name,
            "parties": document.parties,
            "date_filed": document.date_filed,
            "date_discovered": document.date_discovered,
            "file_hash": document.file_hash,
            "local_path": document.local_path,
            "metadata": document.metadata,
        }

        filepath.write_text(json.dumps(metadata, indent=2))
        return filepath

    def resolve_url(self, relative_url: str) -> str:
        """Resolve a relative URL against the base URL."""
        base_url = self.source_config.get("base_url", "")
        return urljoin(base_url, relative_url)

    @abstractmethod
    def search(self, query: str, **kwargs) -> Generator[SearchResult, None, None]:
        """
        Execute a search query and yield results.

        Args:
            query: Search query string
            **kwargs: Additional search parameters

        Yields:
            SearchResult objects
        """
        pass

    @abstractmethod
    def extract_documents(
        self,
        search_result: SearchResult,
    ) -> Generator[PPADocument, None, None]:
        """
        Extract PPA documents from a search result.

        Args:
            search_result: A search result to examine

        Yields:
            PPADocument objects
        """
        pass

    @abstractmethod
    def download_document(self, document: PPADocument) -> bytes | None:
        """
        Download document content.

        Args:
            document: PPADocument with download_url set

        Returns:
            Document content as bytes, or None if download fails
        """
        pass

    def run(
        self,
        queries: list[str] | None = None,
        max_results: int | None = None,
    ) -> list[PPADocument]:
        """
        Run the full scraping pipeline.

        Args:
            queries: List of search queries (uses config if not provided)
            max_results: Maximum number of documents to collect

        Returns:
            List of downloaded PPADocument objects
        """
        if queries is None:
            # Get queries from config
            search_config = self.source_config.get("search_params", {})
            queries = search_config.get("keywords", [])

        collected_documents: list[PPADocument] = []
        seen_hashes: set[str] = set()

        for query in queries:
            logger.info(f"Searching: {query}")

            try:
                for result in self.search(query):
                    self.stats["results_found"] += 1

                    for document in self.extract_documents(result):
                        # Check limits
                        if max_results and len(collected_documents) >= max_results:
                            logger.info(f"Reached max results: {max_results}")
                            return collected_documents

                        # Download document
                        try:
                            content = self.download_document(document)
                            if content:
                                document.compute_hash(content)

                                # Deduplicate
                                if document.file_hash in seen_hashes:
                                    logger.debug(f"Skipping duplicate: {document.title}")
                                    continue

                                seen_hashes.add(document.file_hash)

                                # Save
                                self._save_document(document, content)
                                self._save_metadata(document)
                                collected_documents.append(document)

                        except Exception as e:
                            logger.error(f"Error downloading {document.download_url}: {e}")
                            self.stats["errors"] += 1

                    # Delay between pages
                    time.sleep(self.delay_between_pages)

            except Exception as e:
                logger.error(f"Error in search '{query}': {e}")
                self.stats["errors"] += 1

        logger.info(f"Collection complete. Stats: {self.stats}")
        return collected_documents

    def close(self) -> None:
        """Clean up resources."""
        self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False
