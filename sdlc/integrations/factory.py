from ..config import Settings, integration_setting
from .base import Connector, MockConnector, MockJiraConnector, MockTestRailConnector


class IntegrationConfigError(ValueError):
    pass


def get_connector(kind: str, s: Settings) -> Connector:
    if kind == "mock":
        return MockConnector(s.data_dir / "exports")
    if kind == "mock_jira":
        return MockJiraConnector(s.data_dir / "exports")
    if kind == "mock_testrail":
        return MockTestRailConnector(s.data_dir / "exports")
    required = {
        "jira": ("JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN", "JIRA_PROJECT_KEY"),
        "testrail": ("TESTRAIL_BASE_URL", "TESTRAIL_USER", "TESTRAIL_API_KEY"),
    }
    if kind not in required:
        raise ValueError(
            f"Unsupported integration {kind!r}. "
            "Choose one of: mock, jira, testrail."
        )
    missing = [name for name in required[kind] if not integration_setting(name).strip()]
    if missing:
        raise IntegrationConfigError(
            f"Missing {kind} integration configuration: {', '.join(missing)}"
        )
    if kind == "jira":
        from .jira import JiraConnector
        return JiraConnector()
    from .testrail import TestRailConnector
    return TestRailConnector()
