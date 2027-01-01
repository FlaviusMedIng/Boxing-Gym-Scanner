import logging
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def config():
    return {
        "criteria": {"changing_room_keywords": ["douche", "wc"]},
        "runtime": {"delay_between_requests_seconds": 0, "max_retries": 0},
    }


@pytest.fixture
def logger():
    return logging.getLogger("test")
