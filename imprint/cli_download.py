"""``istaryo download``: fetch the search model and the database once, for an
installation that is offline otherwise (ADR 0637). The CLI starts this process
with ``network.offline`` off, for it alone."""
from __future__ import annotations

import sys

from . import text_files


def main() -> int:
    text_files.utf8_output()
    from . import embeddings, qdrant_runner
    if qdrant_runner.DISABLE_SPAWN:
        print('  Database: your own server (qdrant.no_spawn), nothing to download')
    else:
        print(f'  Database: {qdrant_runner._find_or_download_binary(download_now=True)}')
    if embeddings.mlx_runtime.enabled():
        embeddings._load()
        print('  Search model: ready')
        return 0
    path = embeddings._model_file(download=True)
    print(f'  Search model: {path} ({path.stat().st_size / 1e6:.0f} MB)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
