from importlib.metadata import PackageNotFoundError, version

try:
    APP_VERSION = version("t-rss-backend")
except PackageNotFoundError:  # pragma: no cover — запуск без установки пакета
    APP_VERSION = "0.0.0+local"
