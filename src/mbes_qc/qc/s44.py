"""IHO S-44 edition 6.1.0 (2022), Table 1: minimum standards for hydrographic surveys.

TVU (95 %) = sqrt(a^2 + (b * d)^2)
THU (95 %) = c + k * d
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Order:
    name: str
    a: float              # TVU constant part, m
    b: float              # TVU depth-dependent factor
    thu_c: float          # THU constant part, m
    thu_k: float          # THU depth-dependent factor
    coverage: float       # required bathymetric coverage, fraction


ORDERS: dict[str, Order] = {
    "exclusive": Order("Exclusive", 0.15, 0.0075, 1.0, 0.00, 1.00),
    "special": Order("Special", 0.25, 0.0075, 2.0, 0.00, 1.00),
    "1a": Order("Order 1a", 0.50, 0.013, 5.0, 0.05, 1.00),
    "1b": Order("Order 1b", 0.50, 0.013, 5.0, 0.05, 0.05),
    "2": Order("Order 2", 1.00, 0.023, 20.0, 0.10, 0.05),
}


def get_order(name: str) -> Order:
    try:
        return ORDERS[name.lower()]
    except KeyError:
        raise ValueError(f"unknown S-44 order {name!r}, choose from {list(ORDERS)}") from None


def tvu(depth, order: Order | str) -> np.ndarray:
    """Maximum allowable Total Vertical Uncertainty (95 %) at depth d, m."""
    o = get_order(order) if isinstance(order, str) else order
    d = np.asarray(depth, dtype=float)
    return np.sqrt(o.a**2 + (o.b * d) ** 2)


def thu(depth, order: Order | str) -> np.ndarray:
    """Maximum allowable Total Horizontal Uncertainty (95 %) at depth d, m."""
    o = get_order(order) if isinstance(order, str) else order
    return o.thu_c + o.thu_k * np.asarray(depth, dtype=float)
