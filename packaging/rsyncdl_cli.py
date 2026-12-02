"""Punto di ingresso PyInstaller per la CLI."""
import sys

from rsyncdl.cli import main

sys.exit(main())
