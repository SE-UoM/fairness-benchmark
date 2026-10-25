"""Registry of FAIR tool adapters, selected by `--tool <name>`. Add a tool: write an adapter
implementing tools/base.py:FairTool and add it here."""

from .fair_checker import FairCheckerTool
from .fair_enough import FairEnoughTool
from .fair_eva import FairEvaTool
from .fuji import FujiTool

TOOLS = {"fuji": FujiTool, "fair_enough": FairEnoughTool, "fair_checker": FairCheckerTool,
         "fair_eva": FairEvaTool}
