"""Application-wide constants."""

from __future__ import annotations

APP_VERSION = "1.0"
APP_TITLE = "STL"
APP_TITLE_EN = "STL"
ORGANIZATION = "AstraWorks"

GAME_NAME = "Stellaris"
STEAM_APPID = 281990
WORKSHOP_APPID = 281990

# Steam store app details (no API key required).
STEAM_STORE_URL = "https://store.steampowered.com/api/appdetails"
STEAM_NEWS_URL = "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/"
STEAM_WORKSHOP_BROWSE = (
    "https://steamcommunity.com/workshop/browse/?appid=281990&browsesort=trend&section=readytouseitems"
)
STEAM_WORKSHOP_API = "https://api.steampowered.com/IPublishedFileService/QueryFiles/v1/"
STEAM_APP_URL = "https://store.steampowered.com/app/281990/Stellaris/"
STEAM_DLC_URL = "https://store.steampowered.com/dlc/281990/Stellaris/"

GITHUB_API = "https://api.github.com"
GITHUB_SEARCH_URL = GITHUB_API + "/search/repositories"

PARADOX_MODS_URL = "https://mods.paradoxplaza.com/"
STELLARIS_WIKI_URL = "https://stellaris.paradoxwikis.com/Stellaris_Wiki"
STELLARIS_WIKI_API = "https://stellaris.paradoxwikis.com/api.php"

# Cache lifetimes (seconds)
TTL_STEAM_STORE = 7 * 24 * 3600
TTL_STEAM_NEWS = 30 * 60
TTL_GITHUB_SEARCH = 10 * 60
TTL_GITHUB_REPO = 24 * 3600
TTL_WEB_PAGE = 30 * 60
TTL_GUIDE_SEARCH = 10 * 60

REQUEST_TIMEOUT = 25
AI_REQUEST_TIMEOUT = 120
USER_AGENT = (
    "STL/1.0 (+https://github.com/; desktop launcher; "
    "Python urllib) Mozilla/5.0"
)

# Local data file names
DLC_LOAD_FILE = "dlc_load.json"
CONFIG_FILE = "config.json"
STATE_FILE = "state.json"
STORE_CACHE_FILE = "dlc_store_cache.json"
NEWS_CACHE_FILE = "news_cache.json"
