#!/bin/bash
# Engine + sender tests (stdlib only, no network, no services needed).
cd "$(dirname "$0")/.." && exec python3 -m unittest discover -s tests -v
