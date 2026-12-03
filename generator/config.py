"""Configuration objects for the synthetic dataset generator."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path


@dataclass(frozen=True)
class GenerateConfig:
    """Parameters controlling size and shape of the generated dataset.

    The defaults produce a full-size dataset (~1M order lines). The demo
    Compose stack overrides ``order_lines`` to keep startup fast.
    """

    out_dir: Path = Path("data")
    order_lines: int = 1_000_000
    months: int = 36
    seed: int = 42
    end_date: date = field(default_factory=date.today)
    customers: int = 5_000
    products: int = 800
    stores: int = 12
    inventory_months: int = 12
    inventory_products_per_store: int = 150

    def __post_init__(self) -> None:
        if self.order_lines < 1:
            raise ValueError("order_lines must be positive")
        if self.months < 1:
            raise ValueError("months must be positive")
        if self.customers < 1 or self.products < 1 or self.stores < 1:
            raise ValueError("entity counts must be positive")

    @property
    def incoming_dir(self) -> Path:
        return self.out_dir / "incoming"

    @property
    def erp_dir(self) -> Path:
        return self.out_dir / "erp"

    @property
    def api_dir(self) -> Path:
        return self.out_dir / "api"

    def ensure_dirs(self) -> None:
        """Create output directories."""
        for path in (self.incoming_dir, self.erp_dir, self.api_dir):
            path.mkdir(parents=True, exist_ok=True)
