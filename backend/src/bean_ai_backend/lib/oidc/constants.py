from datetime import timedelta

TIMEOUT_SECONDS = 5.0
DISCOVERY_PATH = "/.well-known/openid-configuration"

# Asymmetric only: with HS256 in here, the public key would work as the signing secret.
ALGORITHMS = ("RS256", "RS384", "RS512", "PS256", "ES256", "ES384", "ES512", "EdDSA")

# Fetched again this often, so a key the issuer withdrew stops working.
KEYS_MAX_AGE = timedelta(hours=1)
# At most one fetch in this time, whatever key ids people send and whether or not it worked.
KEYS_MIN_INTERVAL = timedelta(seconds=30)

# For clocks that differ a little.
LEEWAY = timedelta(seconds=30)
