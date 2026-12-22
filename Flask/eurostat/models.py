from dataclasses import dataclass


@dataclass
class EurostatDataset:
    """Définition d'un dataset Eurostat"""
    code: str
    name: str
    description: str
    category: str
    frequency: str
    unit: str
    last_update: str
    url: str