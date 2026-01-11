#!/usr/bin/env python3
"""
PPA Finding Engine - Main Runner

Orchestrates the collection of Power Purchase Agreement documents
from multiple sources worldwide.

Usage:
    python -m src.main --help
    python -m src.main run --source sec_edgar --max-results 100
    python -m src.main run --all
    python -m src.main stats
"""

import json
import logging
from datetime import datetime
from pathlib import Path

import click
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

# Import scrapers
from .scrapers.sec_edgar_scraper import SECEdgarScraper
from .scrapers.ferc_scraper import FERCScraper
from .scrapers.world_bank_scraper import WorldBankScraper

console = Console()

# Registry of available scrapers
SCRAPERS = {
    "sec_edgar": SECEdgarScraper,
    "ferc_elibrary": FERCScraper,
    "world_bank_ppp": WorldBankScraper,
}


def setup_logging(verbose: bool = False) -> None:
    """Configure logging."""
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler("ppa_engine.log"),
        ],
    )


@click.group()
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose logging")
def cli(verbose: bool) -> None:
    """PPA Finding Engine - Collect Power Purchase Agreements globally."""
    setup_logging(verbose)


@cli.command()
@click.option("--source", "-s", multiple=True, help="Specific source(s) to scrape")
@click.option("--all", "run_all", is_flag=True, help="Run all available scrapers")
@click.option("--max-results", "-n", type=int, default=None, help="Maximum documents per source")
@click.option("--queries", "-q", multiple=True, help="Custom search queries")
def run(source: tuple, run_all: bool, max_results: int | None, queries: tuple) -> None:
    """Run PPA collection from specified sources."""
    sources_to_run = []

    if run_all:
        sources_to_run = list(SCRAPERS.keys())
    elif source:
        sources_to_run = list(source)
    else:
        console.print("[yellow]No source specified. Use --source or --all[/yellow]")
        console.print("\nAvailable sources:")
        for name in SCRAPERS.keys():
            console.print(f"  - {name}")
        return

    # Validate sources
    for s in sources_to_run:
        if s not in SCRAPERS:
            console.print(f"[red]Unknown source: {s}[/red]")
            return

    total_documents = []

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        for source_name in sources_to_run:
            task = progress.add_task(f"Scraping {source_name}...", total=None)

            try:
                scraper_class = SCRAPERS[source_name]
                with scraper_class() as scraper:
                    query_list = list(queries) if queries else None
                    documents = scraper.run(queries=query_list, max_results=max_results)
                    total_documents.extend(documents)

                    console.print(
                        f"[green]✓ {source_name}: {len(documents)} documents[/green]"
                    )
                    console.print(f"  Stats: {scraper.stats}")

            except Exception as e:
                console.print(f"[red]✗ {source_name}: {e}[/red]")

            progress.remove_task(task)

    # Summary
    console.print("\n" + "=" * 50)
    console.print(f"[bold]Total documents collected: {len(total_documents)}[/bold]")


@cli.command()
def stats() -> None:
    """Show statistics about collected documents."""
    data_dir = Path("data")
    metadata_dir = data_dir / "metadata"

    if not metadata_dir.exists():
        console.print("[yellow]No documents collected yet.[/yellow]")
        return

    # Collect statistics
    stats = {
        "total": 0,
        "by_source": {},
        "by_country": {},
        "by_type": {},
        "by_file_type": {},
    }

    for source_dir in metadata_dir.iterdir():
        if not source_dir.is_dir():
            continue

        source_name = source_dir.name
        stats["by_source"][source_name] = 0

        for json_file in source_dir.glob("*.json"):
            try:
                with open(json_file) as f:
                    doc = json.load(f)

                stats["total"] += 1
                stats["by_source"][source_name] += 1

                country = doc.get("country", "Unknown")
                stats["by_country"][country] = stats["by_country"].get(country, 0) + 1

                doc_type = doc.get("document_type", "Unknown")
                stats["by_type"][doc_type] = stats["by_type"].get(doc_type, 0) + 1

                file_type = doc.get("file_type", "Unknown")
                stats["by_file_type"][file_type] = (
                    stats["by_file_type"].get(file_type, 0) + 1
                )

            except Exception:
                continue

    # Display statistics
    console.print("\n[bold]PPA Collection Statistics[/bold]\n")
    console.print(f"Total documents: {stats['total']}")

    # By source table
    table = Table(title="Documents by Source")
    table.add_column("Source", style="cyan")
    table.add_column("Count", justify="right")

    for source, count in sorted(stats["by_source"].items()):
        table.add_row(source, str(count))

    console.print(table)

    # By country table
    table = Table(title="Documents by Country")
    table.add_column("Country", style="cyan")
    table.add_column("Count", justify="right")

    for country, count in sorted(
        stats["by_country"].items(), key=lambda x: x[1], reverse=True
    )[:10]:
        table.add_row(country, str(count))

    console.print(table)

    # By type table
    table = Table(title="Documents by Type")
    table.add_column("Type", style="cyan")
    table.add_column("Count", justify="right")

    for doc_type, count in sorted(
        stats["by_type"].items(), key=lambda x: x[1], reverse=True
    ):
        table.add_row(doc_type, str(count))

    console.print(table)


@cli.command()
def sources() -> None:
    """List available data sources."""
    table = Table(title="Available Data Sources")
    table.add_column("Source ID", style="cyan")
    table.add_column("Description")
    table.add_column("Status")

    source_info = {
        "sec_edgar": ("SEC EDGAR (US Securities Filings)", "✓ Implemented"),
        "ferc_elibrary": ("FERC eLibrary (US Federal Energy Regulatory)", "✓ Implemented"),
        "world_bank_ppp": ("World Bank PPP Library", "✓ Implemented"),
        "cerc_india": ("Central Electricity Regulatory Commission (India)", "○ Planned"),
        "nersa_south_africa": ("NERSA (South Africa)", "○ Planned"),
        "adb_projects": ("Asian Development Bank Projects", "○ Planned"),
        "erc_philippines": ("Energy Regulatory Commission (Philippines)", "○ Planned"),
    }

    for source_id, (desc, status) in source_info.items():
        table.add_row(source_id, desc, status)

    console.print(table)


@cli.command()
@click.argument("source")
@click.option("--query", "-q", required=True, help="Search query")
@click.option("--limit", "-n", type=int, default=5, help="Number of results")
def test(source: str, query: str, limit: int) -> None:
    """Test a scraper with a single query."""
    if source not in SCRAPERS:
        console.print(f"[red]Unknown source: {source}[/red]")
        return

    console.print(f"Testing {source} with query: {query}")

    try:
        scraper_class = SCRAPERS[source]
        with scraper_class() as scraper:
            count = 0
            for result in scraper.search(query):
                console.print(f"\n[bold]{result.title}[/bold]")
                console.print(f"  URL: {result.url}")
                console.print(f"  Date: {result.date}")
                if result.snippet:
                    console.print(f"  Snippet: {result.snippet[:100]}...")

                count += 1
                if count >= limit:
                    break

            console.print(f"\n[green]Found {count} results[/green]")

    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")


@cli.command()
def export() -> None:
    """Export collected document metadata to CSV."""
    import csv
    from datetime import datetime

    data_dir = Path("data")
    metadata_dir = data_dir / "metadata"

    if not metadata_dir.exists():
        console.print("[yellow]No documents to export.[/yellow]")
        return

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_file = data_dir / f"ppa_documents_{timestamp}.csv"

    documents = []

    for source_dir in metadata_dir.iterdir():
        if not source_dir.is_dir():
            continue

        for json_file in source_dir.glob("*.json"):
            try:
                with open(json_file) as f:
                    doc = json.load(f)
                    documents.append(doc)
            except Exception:
                continue

    if not documents:
        console.print("[yellow]No documents found.[/yellow]")
        return

    # Write CSV
    fieldnames = [
        "source",
        "title",
        "country",
        "state_province",
        "document_type",
        "file_type",
        "date_filed",
        "source_url",
        "download_url",
        "local_path",
        "file_hash",
    ]

    with open(output_file, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(documents)

    console.print(f"[green]Exported {len(documents)} documents to {output_file}[/green]")


if __name__ == "__main__":
    cli()
