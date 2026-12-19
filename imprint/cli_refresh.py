"""Refresh uses the same fingerprinted, failure-safe pipeline as ingestion.

Usage: python -m imprint.cli_refresh <target_dir> <dir:project> ...
"""
from .cli_index import main as index_sources
from .text_files import utf8_output


def main():
    utf8_output()
    index_sources(command="refresh")


if __name__ == "__main__":
    main()
