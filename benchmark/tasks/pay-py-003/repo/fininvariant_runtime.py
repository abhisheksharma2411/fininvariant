"""Stand-ins for the runtime error types, used when tests import the service
directly. Under the FinInvariant harness the driver provides the real module."""


class ProviderError(Exception):
    def __init__(self, type_="api_error", message="", status=400):
        super().__init__(f"{type_}: {message}")
        self.type = type_
        self.message = message
        self.status = status


class ProviderTimeout(Exception):
    pass
