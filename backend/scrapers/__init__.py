from .agora import AgoraScraper
from .daraz import DarazScraper
from .othoba import OthobaScraper
from .shwapno import ShwapnoScraper
from .unimart import UnimartScraper

# Pandamart (Foodpanda grocery) was removed in favour of Othoba: Foodpanda
# gates listings by a delivery-location cookie and aggressively blocks
# headless browsers, which is the wrong battle for an MVP price tracker.
# Chaldal was retired in Dec 2026 after catalog.chaldal.com's SSL certificate
# expired and all endpoints became unreachable (remains in git history).
SCRAPERS = {
    "shwapno": ShwapnoScraper,
    "othoba":  OthobaScraper,
    "unimart": UnimartScraper,
    "daraz":   DarazScraper,
    "agora":   AgoraScraper,
}

__all__ = ["ShwapnoScraper", "OthobaScraper", "UnimartScraper", "DarazScraper",
           "AgoraScraper", "SCRAPERS"]
