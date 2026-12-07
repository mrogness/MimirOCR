"""Kraken-only entry point (also used by PyInstaller)."""
from backend.workers.server import serve


def initialize(config):
    """Set PyTorch thread limits, load one Kraken model, and return a handler that segments
    pages with that model and run configuration.
    """
    import os
    import logging
    import torch
    from backend.workers.segmenter.engine import create_segmenter, segment

    # The worker's stderr is captured by WorkerClient and included in failures.
    # Keep per-region start/completion timings without enabling noisy ML logs.
    logger = logging.getLogger("backend.workers.segmenter")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False

    torch.set_num_threads(int(os.environ["MIMIR_SEGMENTATION_THREADS"]))
    torch.set_num_interop_threads(1)
    model = create_segmenter()
    return lambda page: segment(page, config, model)


if __name__ == "__main__":
    from multiprocessing import freeze_support
    freeze_support()
    serve("segmenter", initialize)
