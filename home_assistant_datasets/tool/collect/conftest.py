"""Model scraping test fixtures."""

# Load pytest_synthetic_home before pytest_scrape so pytest_scrape's
# synthetic_home_yaml fixture overrides pytest_synthetic_home's default.
pytest_plugins = [
    "home_assistant_datasets.plugins.pytest_synthetic_home",
    "home_assistant_datasets.plugins.pytest_scrape",
]
