"""Constants for the XCC integration."""

from datetime import timedelta

DOMAIN = "xcc"
CONF_HOST = "host"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_LINE_VOLTAGE = "line_voltage"
CONF_POWER_FACTOR = "power_factor"
DEFAULT_HOST = "http://192.168.0.122"
DEFAULT_LINE_VOLTAGE = 400.0
DEFAULT_POWER_FACTOR = 0.9
DEFAULT_SCAN_INTERVAL = timedelta(seconds=10)
PLATFORMS = ["sensor", "binary_sensor"]
