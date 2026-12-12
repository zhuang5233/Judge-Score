"""The field-network listener serves team forms and bound terminals. The scoring console keeps its own settings."""
from settings import *

ROOT_URLCONF="team_urls"
# The first middleware checks Host against the current interface, including Wi-Fi changes.
ALLOWED_HOSTS=["*"]
MIDDLEWARE=["competition.team_network.FieldHostMiddleware",*MIDDLEWARE]
MIDDLEWARE=[*MIDDLEWARE,"competition.team_network.TerminalGuard"]
CSRF_COOKIE_NAME="aerial_team_csrf"
SESSION_COOKIE_NAME="aerial_team_session"
if not os.getenv("AE_LAN_HOST"):
    SECURE_CROSS_ORIGIN_OPENER_POLICY=None
