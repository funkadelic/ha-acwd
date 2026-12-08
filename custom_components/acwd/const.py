"""Constants for the ACWD Water Usage integration."""

# -- Domain ---------------------------------------------------------------
DOMAIN = "acwd"

# -- Configuration ---------------------------------------------------------
CONF_ACCOUNT_NUMBER = "account_number"
CONF_CHANNEL = "channel"
CONF_RATE_PER_UNIT = "rate_per_unit"
CONF_SESSION_COOKIES = "session_cookies"
CONF_SESSION_STARTED = "session_started"  # epoch seconds of the login behind the saved cookies
CONF_SESSION_CONFIRMED = "session_confirmed"  # epoch seconds the saved session was last seen alive

# -- Portal Session --------------------------------------------------------
# Cookie names the portal sets; add a name here if a live login shows another auth cookie.
SESSION_COOKIE_NAMES = (
    "ASP.NET_SessionId",
    "ApplicationGatewayAffinity",
    "ApplicationGatewayAffinityCORS",
)

# -- Default Values --------------------------------------------------------
DEFAULT_NAME = "ACWD Water"
DEFAULT_RATE_PER_UNIT = 5.38  # USD per 748-gallon unit, effective March 1, 2026

# -- Units -----------------------------------------------------------------
UNIT_HCF = "HCF"  # Hundred Cubic Feet
UNIT_GALLONS = "gal"

# -- Conversions -----------------------------------------------------------
HCF_TO_GALLONS = 748  # 1 HCF = 748 gallons
GALLONS_TO_LITERS = 3.78541  # 1 gallon = 3.78541 liters

# -- Date/Time Formats -----------------------------------------------------
DATE_FORMAT_SLASH_MDY = "%m/%d/%Y"
DATE_FORMAT_LONG = "%B %d, %Y"
TIME_FORMAT_12HR = "%I:%M %p"

# -- API Response Keys -----------------------------------------------------
KEY_D = "d"
KEY_STATUS = "STATUS"
KEY_MESSAGE = "Message"
KEY_TABLE = "Table"
KEY_MASKED_PHONE = "MaskedPhone"
KEY_MASKED_EMAIL = "MaskedEmail"
KEY_DT_RESPONSE = "dtResponse"
KEY_DT_STATUS = "Status"

# -- MFA -------------------------------------------------------------------
# The portal's authenticationType values for the verification channel.
MFA_CHANNEL_SMS = 1
MFA_CHANNEL_EMAIL = 2
# Form option value to the portal channel number.
MFA_CHANNEL_OPTIONS = {"sms": MFA_CHANNEL_SMS, "email": MFA_CHANNEL_EMAIL}
# Form option value to the MfaRequired attribute holding its masked destination.
MFA_CHANNEL_MASKED_ATTR = {"sms": "masked_phone", "email": "masked_email"}

# -- Logging Messages ------------------------------------------------------
LOG_NETWORK_ERROR = "Network error reaching %s: %s"

# -- HTTP Timeouts ---------------------------------------------------------
HTTP_CONNECT_TIMEOUT = 10  # seconds to establish connection
HTTP_READ_TIMEOUT = 30  # seconds to receive response
HTTP_TIMEOUT = (HTTP_CONNECT_TIMEOUT, HTTP_READ_TIMEOUT)
