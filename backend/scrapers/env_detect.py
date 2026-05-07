"""
Environment detection — returns platform type, Playwright browser args, and a
list of human-readable warnings about scraper limitations in the current env.

Supports: WSL2, Docker (host or bridge network), CI, native Linux, macOS, Windows.
Scrapers import this instead of hardcoding platform-specific flags.
The Admin page surfaces `warnings` so users see exactly what is unavailable
and why, instead of silent failures.
"""
import os
import sys
from dataclasses import dataclass
from functools import lru_cache


@dataclass(frozen=True)
class EnvProfile:
    platform: str           # "wsl2" | "docker-host" | "docker-bridge" | "ci" | "linux" | "macos" | "windows"
    playwright_args: tuple
    residential_ip: bool    # True if scraping is likely to succeed against bot-detected sites
    warnings: tuple         # Human-readable strings shown in Admin page

    @property
    def is_docker(self) -> bool:
        return self.platform.startswith("docker")


@lru_cache(maxsize=1)
def detect() -> EnvProfile:
    plat = _detect_platform()
    return EnvProfile(
        platform=plat,
        playwright_args=tuple(_pw_args(plat)),
        residential_ip=plat in ("docker-host", "linux", "macos", "windows"),
        warnings=tuple(_warnings(plat)),
    )


def _detect_platform() -> str:
    if sys.platform == "darwin":
        return "macos"
    if sys.platform == "win32":
        return "windows"
    # Linux family — distinguish Docker (host vs bridge), WSL2, CI, bare metal.
    # Check Docker first because /proc/version may also contain "microsoft"
    # when Docker Desktop runs on top of WSL2.
    if os.path.exists("/.dockerenv"):
        if os.getenv("JIA_NETWORK_MODE", "").lower() == "host":
            return "docker-host"
        if _default_gateway_in_docker_bridge_range():
            return "docker-bridge"
        return "docker-bridge"  # conservative default
    try:
        with open("/proc/version") as f:
            if "microsoft" in f.read().lower():
                return "wsl2"
    except OSError:
        pass
    if os.getenv("CI") or os.getenv("GITHUB_ACTIONS") or os.getenv("GITLAB_CI"):
        return "ci"
    return "linux"


def _default_gateway_in_docker_bridge_range() -> bool:
    """Heuristic: Docker bridge default gateways live in 172.16.0.0/12."""
    try:
        with open("/proc/net/route") as f:
            lines = f.readlines()[1:]
        for line in lines:
            fields = line.split()
            if len(fields) < 3:
                continue
            if fields[1] == "00000000":  # default route
                gw_hex = fields[2]
                octets = [int(gw_hex[i:i + 2], 16) for i in range(6, -1, -2)]
                if octets[0] == 172 and 16 <= octets[1] <= 31:
                    return True
                return False
    except (OSError, IndexError, ValueError):
        pass
    return False


def _pw_args(platform: str) -> list[str]:
    """
    Return the minimal set of Chromium flags for the environment.
    macOS / Windows run with normal sandbox. Linux/Docker/WSL2/CI containers
    need sandbox disabled + GPU off because the container's user namespace
    differs from the host's even when networking is shared.
    """
    base = ["--disable-blink-features=AutomationControlled"]
    if platform in ("wsl2", "docker-bridge", "docker-host", "ci", "linux"):
        base += [
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-gpu",
            "--disable-setuid-sandbox",
        ]
    return base


def _warnings(platform: str) -> list[str]:
    """Surfaceable warnings the Admin page shows so users aren't blind to limits."""
    if platform == "wsl2":
        return [
            "WSL2 detected. Workday and Cloudflare-protected scrapers will be "
            "blocked at the network layer (TCP fingerprinting). For full "
            "scraper coverage, switch to Docker with network_mode: host "
            "(see docker-compose.yml) or run natively on the host.",
        ]
    if platform == "docker-bridge":
        return [
            "Docker bridge network detected. Workday and Cloudflare-protected "
            "scrapers may be blocked because the container's IP is treated as "
            "a datacenter signature. Set JIA_NETWORK_MODE=host and "
            "network_mode: host in docker-compose.yml for full coverage.",
        ]
    if platform == "ci":
        return [
            "CI environment detected. Bot-detected sites (Workday, LinkedIn, "
            "Glassdoor) are likely to be blocked. Use this environment for "
            "unit tests and ATS API scrapers (Greenhouse, Lever) only.",
        ]
    return []
