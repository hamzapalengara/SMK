#!/usr/bin/env python3
"""Proxy runner for event text extraction."""

import sys
from pathlib import Path

if __name__ == "__main__":
    backend_dir = Path(__file__).resolve().parent
    sys.path.insert(0, str(backend_dir))
    
    from base.events.event_text_extractor import main
    sys.exit(main())
