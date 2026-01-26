# Kip Financial Verifier

## Data Sources
* **The Motley Fool:** Used for fetching free earnings call transcripts (https://www.fool.com/).
* **Yahoo Finance:** Used for retrieving free, structured financial data (https://finance.yahoo.com/).
* **Web Search:** Dynamic sources found during runtime are logged in `report.json` after running `verifier_engine.py` successfully.

## Key Decisions
* **LLM Call Routing:** 
* **LLM Call Chaining:**
* **Hybrid Testing Strategy:** Adopted a dual approach for quality assurance:
    * **Deterministic Testing:** Applied to hard financial data (e.g., matching revenue figures against SEC filings).
    * **Probabilistic Analytics:** Applied to LLM outputs (e.g., providing confidence scores and source citations for qualitative claims).

## Areas for Improvement
* **Advanced Web Scraper:** Develop an automated scraper to locate earnings call links for the last 4 quarters of a given company, removing the manual URL input step.
* **Search Optimization:** Web searching is currently a latency bottleneck and token expense. Future iterations would reserve web search as a fallback mechanism, prioritizing the LLM's internal knowledge base for common facts to improve speed and depth.
* **GUI Development:** Create a graphical user interface using the structured data from `report.json`. This would allow for annotating transcripts with visual indicators (e.g., color-coding) to show whether a claim is verified, misleading, or opinion, along with its supporting sources.
