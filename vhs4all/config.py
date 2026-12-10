"""Configuration: a small TOML file with safe defaults.

Search order: --config PATH, $VHS4ALL_CONFIG, ~/.config/vhs4all/config.toml,
/etc/vhs4all/config.toml. A missing file is fine: defaults are used.
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_PATHS = [
    Path("~/.config/vhs4all/config.toml").expanduser(),
    Path("/etc/vhs4all/config.toml"),
]
PACKAGE_DIR = Path(__file__).resolve().parent
REPO_DIR = PACKAGE_DIR.parent


@dataclass
class Config:
    media_root: Path = Path("/media/vhs4all")
    movies_subdir: str = "Movies"
    photos_subdir: str = "Photos"
    state_dir: Path = Path("~/.local/state/vhs4all").expanduser()
    fullscreen: bool = True
    ui_scale: float = 1.0             # 1.0 = sized for a ~50-55" TV at couch distance
    mpv_binary: str = "mpv"
    mpv_config_dir: Path = REPO_DIR / "config" / "mpv"
    hwdec: str = "auto-safe"
    mpv_extra_args: list[str] = field(default_factory=list)
    tv_backend: str = "mock"          # "mock" or "cec"
    cec_device: str = "/dev/cec0"
    cable_physical_address: str = "1.0.0.0"
    cable_switch_method: str = "active-source"  # or "set-stream-path"
    slideshow_seconds: int = 8
    slideshow_shuffle: bool = False
    # Settings screen (for family/staff): reached by pressing this sequence on the Home screen
    unlock_code: list[str] = field(default_factory=lambda: "up up down down left right left right".split())
    wifi_backend: str = "auto"        # "auto" (NetworkManager if there is a Wi-Fi adapter, else mock), "nmcli", "mock"
    wan_ip_url: str = "https://api.ipify.org"   # "" = don't look up the internet address
    # IR remotes: ignored while another TV input is showing (needs the HDMI-CEC watcher,
    # deploy/vhs4all-cec-watch.service; without it they always work). These buttons
    # switch the TV to this box from any input: "ir:0x800f040d" = green button on a
    # Windows MCE remote.
    remote_ir_only_on_screen: bool = True
    remote_wake_buttons: list[str] = field(default_factory=lambda: ["ir:0x800f040d"])
    source_path: Path | None = None

    @property
    def movies_dir(self) -> Path:
        return _find_subdir(self.media_root, self.movies_subdir)

    @property
    def movies_dirs(self) -> list[Path]:
        """Both "Movies" and "Home Movies" if a drive has both: their movies are
        shown together, so nothing on the drive is silently left out."""
        return find_folders(self.media_root, self.movies_subdir) or [self.movies_dir]

    @property
    def photos_dir(self) -> Path:
        return _find_subdir(self.media_root, self.photos_subdir)


# Other names accepted for a folder. "Home Movies" is what the Home screen calls them,
# so a drive labelled that way works too.
FOLDER_ALIASES = {"movies": ("Home Movies",)}


def _lookup(root: Path, name: str) -> Path | None:
    try:
        if (root / name).is_dir():
            return root / name
        for child in root.iterdir():
            if child.is_dir() and child.name.lower() == name.lower():
                return child
    except OSError:
        pass
    return None


def _has_files(folder: Path) -> bool:
    try:
        return any(not p.name.startswith(".") for p in folder.iterdir())
    except OSError:
        return False


def find_folders(root: Path, name: str) -> list[Path]:
    """Every folder in root that answers to name: any case, or an alias ("Movies"
    and "Home Movies"). The configured name comes first."""
    names = [name] + [a for a in FOLDER_ALIASES.get(name.lower(), ()) if a.lower() != name.lower()]
    found = []
    for p in (_lookup(root, n) for n in names):
        if p is not None and p not in found:
            found.append(p)
    return found


def find_folder(root: Path, name: str) -> Path | None:
    """The main one of find_folders (the configured name, unless it is empty and
    an alias isn't); None if none is there."""
    found = find_folders(root, name)
    return next((p for p in found if _has_files(p)), found[0]) if found else None


def _find_subdir(root: Path, name: str) -> Path:
    """root/name, forgiving about case and aliases; root/name if nothing is there yet."""
    return find_folder(root, name) or root / name


def _p(value: str) -> Path:
    return Path(os.path.expandvars(value)).expanduser()


def load(path: str | os.PathLike | None = None) -> Config:
    cfg = Config()
    candidates = [Path(path)] if path else []
    if not path and os.environ.get("VHS4ALL_CONFIG"):
        candidates.append(Path(os.environ["VHS4ALL_CONFIG"]))
    if not path:
        candidates += DEFAULT_PATHS
    src = next((c for c in candidates if c.is_file()), None)
    if path and src is None:
        raise FileNotFoundError(path)
    if src is None:
        return cfg

    data = tomllib.loads(src.read_text(encoding="utf-8"))
    cfg.source_path = src
    media = data.get("media", {})
    cfg.media_root = _p(media.get("root", str(cfg.media_root)))
    cfg.movies_subdir = media.get("movies_subdir", cfg.movies_subdir)
    cfg.photos_subdir = media.get("photos_subdir", cfg.photos_subdir)
    cfg.state_dir = _p(data.get("state", {}).get("dir", str(cfg.state_dir)))
    cfg.fullscreen = bool(data.get("display", {}).get("fullscreen", cfg.fullscreen))
    cfg.ui_scale = float(data.get("display", {}).get("ui_scale", cfg.ui_scale))
    player = data.get("player", {})
    cfg.mpv_binary = player.get("mpv", cfg.mpv_binary)
    if "config_dir" in player:
        cfg.mpv_config_dir = _p(player["config_dir"])
    cfg.hwdec = player.get("hwdec", cfg.hwdec)
    cfg.mpv_extra_args = list(player.get("extra_args", cfg.mpv_extra_args))
    tv = data.get("tv", {})
    cfg.tv_backend = tv.get("backend", cfg.tv_backend)
    cfg.cec_device = tv.get("cec_device", cfg.cec_device)
    cfg.cable_physical_address = tv.get("cable_physical_address", cfg.cable_physical_address)
    cfg.cable_switch_method = tv.get("cable_switch_method", cfg.cable_switch_method)
    show = data.get("slideshow", {})
    cfg.slideshow_seconds = int(show.get("seconds", cfg.slideshow_seconds))
    cfg.slideshow_shuffle = bool(show.get("shuffle", cfg.slideshow_shuffle))
    st = data.get("settings", {})
    code = st.get("unlock_code", cfg.unlock_code)
    code = code.split() if isinstance(code, str) else [str(c) for c in code]
    if len(code) >= 4 and all(c in ("up", "down", "left", "right", "ok") for c in code):
        cfg.unlock_code = code
    cfg.wifi_backend = st.get("wifi", cfg.wifi_backend)
    cfg.wan_ip_url = st.get("wan_ip_url", cfg.wan_ip_url)
    rem = data.get("remote", {})
    cfg.remote_ir_only_on_screen = bool(rem.get("ir_only_on_screen", cfg.remote_ir_only_on_screen))
    wake = rem.get("wake_buttons", cfg.remote_wake_buttons)
    cfg.remote_wake_buttons = [str(w) for w in (wake if isinstance(wake, list) else [wake])]
    return cfg
