"""quantdesk - the formulas Wall Street desks run on, in plain tested Python."""
from . import execution, market_making, options, portfolio, risk, sizing, stat_arb, volatility

__all__ = ["sizing", "options", "risk", "volatility", "market_making",
           "execution", "stat_arb", "portfolio"]
__version__ = "0.1.0"
