"""Shared fixtures: a Maria home in a temporary folder with one local and one cloud vessel."""
import asyncio

import pytest

from maria.config import ProviderSettings
from maria.core import Maria
from maria.paths import Paths


@pytest.fixture
def make_app(tmp_path):
    apps = []

    def factory(clients: dict | None = None, **settings_patch):
        app = Maria(Paths.resolve(home=tmp_path / "home"))
        app.settings.providers.append(ProviderSettings(id="local", name="Local", kind="openai",
                                                       base_url="http://127.0.0.1:9/v1", locality="local",
                                                       custom=True, models=["m"]))
        app.settings.providers.append(ProviderSettings(id="cloudy", name="Cloudy", kind="openai",
                                                       base_url="https://cloud.example/v1", locality="cloud",
                                                       custom=True, models=["big"]))
        patch = {"active_model": "local/m", "ui": {"suggestions": False}, "memory": {"reflect": False}}
        for key, value in settings_patch.items():
            patch[key] = value if not isinstance(value, dict) else {**patch.get(key, {}), **value}
        app.update_settings(patch)
        if clients is not None:
            real = app.router.client
            app.router.client = lambda provider: clients.get(provider.id) or real(provider)
        apps.append(app)
        return app

    yield factory
    for app in apps:
        try:
            asyncio.run(app.close())
        except RuntimeError:
            pass
