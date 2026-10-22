"""Registry of FAIR tool adapters, selected by `--tool <name>`. Add a tool: write an adapter
implementing tools/base.py:FairTool and add it here."""

from .fair_enough import FairEnoughTool
from .fuji import FujiTool

TOOLS = {"fuji": FujiTool, "fair_enough": FairEnoughTool}
