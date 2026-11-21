#!/usr/bin/env python3
"""Entry point for the object-oriented Spark SQL table and view initializer."""

import sys

from SparkInitializer import SparkInitializer


def main():
  initializer = SparkInitializer(sys.argv[1:])
  initializer.main()


if __name__ == "__main__":
  main()
