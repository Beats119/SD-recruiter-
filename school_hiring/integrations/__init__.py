"""External delivery provider adapters."""


class NotificationDeliveryError(RuntimeError):
    """A safe, displayable delivery error without provider credentials."""
