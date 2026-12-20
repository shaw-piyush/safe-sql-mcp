import os

import pytest

# CI always sets this, so there the database tests can't be skipped by accident
needs_db = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL_READONLY"), reason="DATABASE_URL_READONLY is not set"
)


@pytest.fixture
def anyio_backend():
    return "asyncio"


def pytest_terminal_summary(terminalreporter):
    passed = [report.nodeid for report in terminalreporter.stats.get("passed", [])]
    by_check = sum("::test_check_blocks[" in nodeid for nodeid in passed)
    by_grants = sum("::test_grants_block_write[" in nodeid for nodeid in passed)
    terminalreporter.write_line(
        f"blocked queries: {by_check} stopped by the SQL check, "
        f"{by_grants} writes and locks also stopped by the grants alone"
    )
