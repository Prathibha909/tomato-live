"""All settings in one place. Each can be changed with an environment variable."""
import os

JWT_SECRET = os.getenv("JWT_SECRET") or os.urandom(32).hex()
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "whsec_aiopen_r2_test")
ENABLE_EVAL = os.getenv("ENABLE_EVAL", "false").lower() == "true"
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")

OFFER_TIMEOUT = float(os.getenv("OFFER_TIMEOUT", "30"))    # seconds to accept
OFFLINE_AFTER = float(os.getenv("OFFLINE_AFTER", "60"))    # silent rider goes offline
RADIUS_KM = float(os.getenv("RADIUS_KM", "5"))             # dispatch search radius
SPEED_KMPH = 20.0                                          # used for ETA
WEBHOOK_TOLERANCE = 300                                    # seconds
