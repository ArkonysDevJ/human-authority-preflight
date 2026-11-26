"""Entry point for bootstrap command."""

import logging
import sys

from hap.bootstrap.main import bootstrap

# Configure logging
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)

if __name__ == "__main__":
    sys.exit(bootstrap())
