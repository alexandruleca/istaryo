"""Refresh uses the same fingerprinted, failure-safe pipeline as ingestion.

Usage: python -m imprint.cli_refresh <target_dir> <dir:project> ...
"""
from . import text_files
from .cli_index import main as index_sources


def main():
    text_files.utf8_output()
    index_sources(command="refresh")


if __name__ == "__main__":
    main()
