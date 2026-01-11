# PPA Data Harvesting & Analysis Tool - Brainstorming

## Overview

Build an automated data-mining and aggregation engine to help lawyers find "exit pathways" in legacy fossil-fuel contracts. This is the "search and discovery" layer for a forensic legal audit.

---

## High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                         DATA INGESTION LAYER                        │
├──────────────┬──────────────┬──────────────┬───────────────────────┤
│  Web Scrapers │  PDF Parser  │  OCR Engine  │  API Connectors       │
│  (Playwright) │  (pdf-parse) │  (Tesseract/ │  (MDB/Exchange APIs)  │
│               │              │   Textract)  │                       │
└──────┬───────┴──────┬───────┴──────┬───────┴───────────┬───────────┘
       │              │              │                   │
       ▼              ▼              ▼                   ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      PROCESSING & NLP LAYER                         │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────────┐  │
│  │ Text Clean  │→ │ Clause      │→ │ LLM Classification          │  │
│  │ & Normalize │  │ Segmentation│  │ (GPT-4/Claude for archetypes)│  │
│  └─────────────┘  └─────────────┘  └─────────────────────────────┘  │
└─────────────────────────────────┬───────────────────────────────────┘
                                  ▼
┌─────────────────────────────────────────────────────────────────────┐
│                         STORAGE LAYER                               │
│  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────────┐  │
│  │ PostgreSQL      │  │ Elasticsearch   │  │ Vector DB           │  │
│  │ (structured     │  │ (full-text      │  │ (semantic search)   │  │
│  │  metadata)      │  │  search)        │  │                     │  │
│  └─────────────────┘  └─────────────────┘  └─────────────────────┘  │
└─────────────────────────────────┬───────────────────────────────────┘
                                  ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      PRESENTATION LAYER                             │
│  ┌─────────────────────────┐  ┌─────────────────────────────────┐   │
│  │ Legal Team Dashboard    │  │ Government "Pathways" Interface │   │
│  │ (full search, export)   │  │ (guided decision tree)          │   │
│  └─────────────────────────┘  └─────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Core Requirements

### 1. Automated Harvesting
Scrape and ingest documents from fragmented public sources (PDFs, HTML tables, scanned images).

### 2. OCR & Text Extraction
Many PPAs are uploaded as non-searchable scans. The tool must convert these into clean, indexed text.

### 3. Jurisdiction Tagging
Organize data by country (Vietnam, Indonesia, Philippines) and project type (Coal, Gas, Renewables).

---

## Target Data Sources (The "Haystack")

| Source | Description | Accessibility |
|--------|-------------|---------------|
| **Financial Disclosures** | Stock exchange filings and investor prospectuses where producers must list "Contractual Risks" | Medium - APIs often exist (SGX, HOSE, IDX) |
| **Regulatory Dockets** | Public records from energy ministries or tariff-approval bodies | Hard - Often no API, inconsistent formats |
| **MDB Portals** | World Bank and ADB project files that often mandate contract transparency | Easy - Good APIs, meant to be public |
| **Legal Databases** | Publicly available arbitration records and infrastructure trackers | Medium-Hard - ICSID has some, others paywalled |
| **Commercial Data** | Bloomberg NEF, WoodMac for the 'who, what, where' | Very Hard - Expensive licensing |

---

## Search & Metadata Strategy

The tool needs to isolate specific "archetype" clauses that lawyers will analyze:

### Target Clause Types

| Clause Type | Description | Why It Matters |
|-------------|-------------|----------------|
| **Force Majeure / Change in Law** | Clauses allowing contract pause or alteration due to new environmental regulations | Key exit pathway if new climate laws are enacted |
| **Termination for Convenience** | The "Break Clause"—how much does it cost the offtaker to walk away? | Defines the financial cost of early exit |
| **Take-or-Pay Guarantees** | Fixed payment obligations regardless of whether power is used | Creates stranded cost risk for offtakers |
| **Price Review Mechanisms** | Windows of time where the price can be legally renegotiated | Opportunity for renegotiation without termination |

---

## Technical Decisions

### OCR Strategy Options

| Option | Pros | Cons | Cost |
|--------|------|------|------|
| **Tesseract (open source)** | Free, self-hosted, good for clear docs | Struggles with low-quality scans | Free |
| **AWS Textract** | Excellent table extraction, handles forms | Requires AWS infrastructure | ~$1.50/1000 pages |
| **Google Document AI** | Best accuracy for multilingual (Vietnamese, Bahasa) | Vendor lock-in | ~$1.50/1000 pages |
| **Azure Form Recognizer** | Good custom model training | Similar cost concerns | ~$1.50/1000 pages |

**Recommendation:** For APAC documents with mixed languages, Google Document AI or a hybrid approach (Tesseract first, cloud fallback for failures) is recommended.

### Clause Detection Approaches

#### A) Rule-Based (Regex + Keywords)
```python
# Simple but brittle
FORCE_MAJEURE_PATTERNS = [
    r"force\s+majeure",
    r"act\s+of\s+god",
    r"change\s+in\s+law",
    r"regulatory\s+change",
]

TERMINATION_PATTERNS = [
    r"termination\s+for\s+convenience",
    r"early\s+termination",
    r"break\s+clause",
    r"buyout\s+price",
]

TAKE_OR_PAY_PATTERNS = [
    r"take[\s\-]or[\s\-]pay",
    r"minimum\s+offtake",
    r"capacity\s+payment",
    r"availability\s+payment",
]

PRICE_REVIEW_PATTERNS = [
    r"price\s+review",
    r"tariff\s+adjustment",
    r"escalation\s+clause",
    r"indexation",
]
```

#### B) Fine-tuned Legal LLM
- Train on annotated PPA clauses
- Much more robust but requires labeled training data
- Could use legal-specific models (e.g., LegalBERT)

#### C) Zero-shot LLM Classification (Claude/GPT-4)
- Send clause segments to LLM with classification prompts
- Good accuracy out of the box
- Costly at scale but excellent for MVP

**Recommendation:** Hybrid approach—use regex for initial filtering, then LLM for classification and confidence scoring.

---

## End-Product Deliverables

### 1. Searchable PPA Repository
A backend database for the legal analysis group with:
- Full-text search across all documents
- Metadata filtering (country, project type, date range)
- Clause-level indexing and tagging
- Export capabilities (CSV, JSON, PDF annotations)

### 2. Pathways Interface
A simple front-end (web dashboard or decision tree) where a government official can:
- Select a contract type
- See potential exit options
- View relevant clause excerpts
- Understand financial implications

---

## Proposed Technology Stack

### Backend
- **Runtime:** Node.js (TypeScript) or Python
- **Framework:** FastAPI (Python) or NestJS (Node)
- **Database:** PostgreSQL (structured data) + Elasticsearch (full-text search)
- **Vector DB:** Pinecone or pgvector (semantic search)
- **Queue:** Redis + Bull for job processing

### OCR Pipeline
- **Primary:** Tesseract 5.x with LSTM engine
- **Fallback:** AWS Textract or Google Document AI
- **PDF Processing:** pdf-parse, pdf2image, PyMuPDF

### NLP/ML
- **Clause Classification:** Claude API or GPT-4
- **Embeddings:** OpenAI ada-002 or Cohere
- **Entity Extraction:** spaCy with custom legal entities

### Frontend
- **Framework:** Next.js or React + Vite
- **UI Library:** shadcn/ui or Radix
- **Visualization:** D3.js for decision trees

### Infrastructure
- **Containerization:** Docker + Docker Compose
- **Cloud:** AWS, GCP, or Azure
- **CI/CD:** GitHub Actions

---

## Phased Implementation Approach

### Phase 1: Golden Dataset Builder (MVP)
**Goal:** Get a working tool fast with manual curation

- Manual upload interface for known PPAs (skip scraping initially)
- OCR pipeline (Tesseract + cloud fallback)
- LLM-powered clause extraction with human review
- PostgreSQL + basic full-text search
- Simple React dashboard for legal team

**Deliverables:**
- Upload and process PDFs
- Extract and classify clauses
- Search across documents
- Export results

### Phase 2: Automated Ingestion
**Goal:** Scale data collection

- Web scrapers for MDB portals (World Bank, ADB)
- Stock exchange API integrations
- Scheduled crawling and deduplication
- Quality scoring for OCR results

**Deliverables:**
- Automated document discovery
- Source tracking and provenance
- Duplicate detection

### Phase 3: Advanced Analysis
**Goal:** Deeper insights for lawyers

- Semantic search across clauses
- Cross-document comparison
- Trend analysis by jurisdiction
- Risk scoring for contracts

**Deliverables:**
- "Similar clause" search
- Contract comparison tool
- Jurisdiction analytics dashboard

### Phase 4: Government Interface
**Goal:** User-friendly pathways tool

- Decision tree interface
- Simplified exit pathway recommendations
- Cost estimation tools
- Policy impact modeling

**Deliverables:**
- Public-facing web application
- Guided workflow for officials
- Report generation

---

## Open Questions

1. **Scale:** Roughly how many documents are we talking about? Hundreds? Thousands?

2. **Existing Corpus:** Do you already have a collection of PPAs to start with, or is discovery from scratch part of the MVP?

3. **Language Priority:** Are these documents primarily in English, or do we need robust Vietnamese/Bahasa Indonesian OCR from day one?

4. **Budget Constraints:** Are cloud ML services (Textract, Claude API) viable, or do we need a fully open-source stack?

5. **Team Composition:** Who will be maintaining/using this? Technical lawyers? Data engineers?

6. **Legal Sensitivity:** Any concerns about storing/processing these documents? Some may be confidential even if publicly filed.

7. **Timeline:** Is this a research prototype or production system for government use?

---

## Background: What is a PPA?

### PPA (Power Purchase Agreement)
A long-term legal contract (usually 20–25 years) between a power producer and a buyer. It's the "source code" of an energy project, dictating exactly how much power is sold, at what price, and what happens if someone wants to leave.

### Offtaker
The Buyer. In the APAC region, the offtaker is typically a state-owned utility (e.g., PLN in Indonesia or EVN in Vietnam) that "offtakes" the power from the producer to distribute it to the public.

### The Problem
Offtakers currently think they are "locked in" to buying fossil fuel power even if cleaner, cheaper options exist. This tool aims to reveal the legal pathways that may allow renegotiation or exit.

---

## Next Steps

1. Answer open questions above to refine scope
2. Identify initial document corpus for Phase 1
3. Set up development environment
4. Build OCR pipeline prototype
5. Test clause detection on sample documents
