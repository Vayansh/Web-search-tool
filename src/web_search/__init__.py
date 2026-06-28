"""Local, bounded web research built around SearXNG."""

from .config import Settings
from .models import ResearchReport, SearchResult
from .research import WebResearchTool

__all__ = ["ResearchReport", "SearchResult", "Settings", "WebResearchTool"]
__version__ = "0.1.0"

