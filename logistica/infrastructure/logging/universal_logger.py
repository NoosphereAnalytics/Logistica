"""A basic logger that should work in every file in the project."""

import logging
import os
import inspect
from logistica.core import settings


def setup_logger(log_level=settings.log_level):
    """
    Sets up a logger that writes to both stdout/stderr and a log file.
    The log file name matches the entrypoint of the program, and each log line includes
    the name of the current file.

    Args:
        log_level (str, optional): Logging level (e.g., 'DEBUG', 'INFO'). Defaults to the
                                   PIPELINES_LOG_LEVEL environment variable or 'INFO' if not set.
    """
    # Get the name of the entrypoint script
    entrypoint = inspect.stack()[-1].filename
    entrypoint_name = os.path.basename(entrypoint).replace(".py", "")

    # Determine the logging directory and file
    log_dir = f"/tmp/var/logs/__logistica__"
    os.makedirs(log_dir, exist_ok=True)
    log_file = os.path.join(log_dir, f"{entrypoint_name}.log")

    # Set the logging level
    if log_level is None:
        log_level = settings.log_level.upper()
    log_level = getattr(logging, log_level, logging.INFO)

    # Get the name of the current script emitting the logs
    current_file = inspect.stack()[1].filename
    current_file_name = os.path.basename(current_file)

    # Create a logger
    logger = logging.getLogger(entrypoint_name)

    # Avoid adding handlers multiple times
    if not logger.hasHandlers():
        logger.setLevel(log_level)

        # Create handlers
        stream_handler = logging.StreamHandler()
        file_handler = logging.FileHandler(log_file)

        # Create a formatter
        formatter = logging.Formatter(
            fmt="%(asctime)s [%(levelname)s] %(filename)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        stream_handler.setFormatter(formatter)
        file_handler.setFormatter(formatter)

        # Add handlers to the logger
        logger.addHandler(stream_handler)
        logger.addHandler(file_handler)

    return logger
