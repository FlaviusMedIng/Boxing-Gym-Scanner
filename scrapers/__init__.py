from scrapers.acheter_louer import AcheterLouerScraper
from scrapers.comparis import ComparisScraper
from scrapers.flatfox import FlatfoxScraper
from scrapers.fti import FtiScraper
from scrapers.gim import GimScraper
from scrapers.homegate import HomegateScraper
from scrapers.immobilier_ch import ImmobilierChScraper
from scrapers.moservernet import MoserVernetScraper
from scrapers.naef import NaefScraper
from scrapers.home import HomeSource
from scrapers.netimmo import NetimmoScraper
from scrapers.pilet_renaud import PiletRenaudScraper
from scrapers.realadvisor import RealAdvisorScraper
from scrapers.regies import (
    BoryScraper, ComptoirScraper, DaudinScraper, GerofinanceScraper, GpfScraper, SpgScraper, StorabbleScraper,
)
from scrapers.regies2 import SCRAPERS as REGIES2
from scrapers.regies3 import SCRAPERS as REGIES3
from scrapers.regies4 import SCRAPERS as REGIES4
from scrapers.rosset import RossetScraper


def _mapping() -> dict:
    return {
        "homegate": HomegateScraper,
        "realadvisor": RealAdvisorScraper,
        "rosset": RossetScraper,
        "pilet_renaud": PiletRenaudScraper,
        "comparis": ComparisScraper,
        "immobilier_ch": ImmobilierChScraper,
        "acheter_louer": AcheterLouerScraper,
        "naef": NaefScraper,
        "moservernet": MoserVernetScraper,
        "netimmo": NetimmoScraper,
        "flatfox": FlatfoxScraper,
        "fti": FtiScraper,
        "gim": GimScraper,
        "daudin": DaudinScraper,
        "comptoir_immo": ComptoirScraper,
        "spg": SpgScraper,
        "bory": BoryScraper,
        "gerofinance": GerofinanceScraper,
        "gpf": GpfScraper,
        "storabble": StorabbleScraper,
        **REGIES2,
        **REGIES3,
        **REGIES4,
    }


def build_scrapers(config: dict, logger):
    scrapers = []
    for key, cls in _mapping().items():
        site_cfg = config["sites"].get(key, {})
        if site_cfg.get("enabled"):
            # `home: true` : ce site refuse GitHub, un PC l'a lu pour nous.
            scrapers.append(HomeSource(key, logger) if site_cfg.get("home") else cls(site_cfg, config, logger))
    return scrapers


def build_home_scrapers(config: dict, logger):
    """Les vrais scrapers des sites `home: true`, pour scripts/collect_home.py."""
    sites = config["sites"]
    return [cls(sites[key], config, logger) for key, cls in _mapping().items()
            if sites.get(key, {}).get("enabled") and sites[key].get("home")]
