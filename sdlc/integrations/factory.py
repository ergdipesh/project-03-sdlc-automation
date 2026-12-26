import os

from ..config import Settings
from .base import Connector, MockConnector


def get_connector(kind: str, s: Settings) -> Connector:
    if kind == "jira" and os.getenv("JIRA_BASE_URL"):
        from .jira import JiraConnector
        return JiraConnector()
    if kind == "testrail" and os.getenv("TESTRAIL_BASE_URL"):
        from .testrail import TestRailConnector
        return TestRailConnector()
    return MockConnector(s.data_dir / "exports")
