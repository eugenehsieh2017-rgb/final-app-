import pytest
from plugins.geo_expert.adapters import rag_tools

@pytest.fixture(autouse=True)
def mock_chroma_unconfigured(monkeypatch):
    original = rag_tools.chroma_config
    def mock_config():
        cfg = original()
        cfg["configured"] = False
        return cfg
    monkeypatch.setattr(rag_tools, "chroma_config", mock_config)
