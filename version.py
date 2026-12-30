"""Application version, build metadata, and repository constants.

During GitHub Actions builds, BUILD_COMMIT, BUILD_SHORT_SHA, and BUILD_DATE
are automatically populated with the exact git commit & UTC timestamp.
"""

APP_NAME = "Zpěvník"
APP_VERSION = "1.4.2"
BUILD_COMMIT = "dev"
BUILD_SHORT_SHA = "dev"
BUILD_DATE = ""

# Minimum Zpevnik.exe engine version required by this Python code.
# Bump this (and EXE_ENGINE_VERSION in main.py) ONLY when adding new binary
# dependencies to requirements.txt or changing main.py / build_exe.spec.
MIN_EXE_ENGINE_VERSION = 1

GITHUB_OWNER = "DASVUVS"
GITHUB_REPO = "ZPEVNIK"
GITHUB_BRANCH = "main"
GITHUB_RELEASE_TAG = "latest"
GITHUB_REPO_URL = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}"
