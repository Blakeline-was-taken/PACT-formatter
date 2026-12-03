"""
Every file and folder the GUI reads or writes, in one place.

Data file locations come from config.json (cards_file_path, sigils_file_path,
traits_file_path, assets_dir), so moving a file only needs a config change.
"""

from pathlib import Path

from model import DEFAULT_CONFIG

# Project root folder (the one containing main.py).
ROOT = Path(__file__).resolve().parent.parent

CONFIG_PATH = ROOT / "config.json"
LOG_PATH = ROOT / "error.log"
EXPORTS_PATH = ROOT / "exports"

# Data files.
DATA_PATH = ROOT / "data"
FONTS_PATH = DATA_PATH / "fonts"
CARDS_PATH = ROOT / DEFAULT_CONFIG["cards_file_path"]
SIGILS_PATH = ROOT / DEFAULT_CONFIG["sigils_file_path"]
TRAITS_PATH = ROOT / DEFAULT_CONFIG["traits_file_path"]

# Image assets.
GENERAL_ASSETS_PATH = ROOT / DEFAULT_CONFIG["assets_dir"] / "general_assets"
CARD_ART_PATH = GENERAL_ASSETS_PATH / "card_art"
SIGIL_ICONS_PATH = GENERAL_ASSETS_PATH / "sigils"
CONDUIT_SIGIL_ICONS_PATH = GENERAL_ASSETS_PATH / "conduit_sigil_indicators"

# Export subfolders (inside the chosen output folder).
CARD_EXPORT_FOLDER = "cards"
TRAIT_EXPORT_FOLDER = "traits"

# One subfolder per sigil export format: {format name shown in the GUI: folder}.
SIGIL_EXPORT_FOLDERS = {
    "Standard": "sigils",
    "Shortened": "short sigils",
    "Base game": "base game sigils",
    "Patch": "sigil patches",
}

# Added to the filename of patch exports: "<Sigil>_patch.png".
SIGIL_PATCH_SUFFIX = "_patch"
SIGIL_PATCH_FORMAT = "Patch"

# Written by the command-line exporter only, but cleaned up when a sigil is deleted.
SIGIL_ICON_EXPORT_FOLDER = "sigil icons"
