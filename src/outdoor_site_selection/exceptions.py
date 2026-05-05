class OutdoorSiteSelectionError(Exception):
    """Base exception for all pipeline errors."""


class GeocodeError(OutdoorSiteSelectionError):
    """Failed to geocode the location name."""


class DemCoverageError(OutdoorSiteSelectionError):
    """DEM data does not cover the requested area."""


class NoCandidatesError(OutdoorSiteSelectionError):
    """No candidate sites matched the given criteria."""


class ConfigError(OutdoorSiteSelectionError):
    """Invalid configuration parameters."""
