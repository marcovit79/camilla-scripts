#!/usr/bin/env python3
"""CLI entry point for the object-oriented DuckDB CSV view initializer."""

import os
import sys

if __package__ in (None, ""):
  sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
  from csv_db.DuckDbInitializer import DuckDbInitializer
else:
  from .DuckDbInitializer import DuckDbInitializer


def main():
  initializer = DuckDbInitializer(sys.argv[1:])
  initializer.main()


if __name__ == "__main__":
  main()
