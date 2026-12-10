"""Repository provider boundary: no configuration switch enables external I/O."""
from enum import Enum


class Mode(str,Enum):
    LOCAL_SIMULATOR='LOCAL_SIMULATOR'
    OFFLINE_PROVIDER_FIXTURES='OFFLINE_PROVIDER_FIXTURES'
    EXTERNAL_TEST_READ_ONLY='EXTERNAL_TEST_READ_ONLY'
    EXTERNAL_TEST_WRITE_DISABLED='EXTERNAL_TEST_WRITE_DISABLED'
    EXTERNAL_LIVE_DISABLED='EXTERNAL_LIVE_DISABLED'


class ExternalExecutionDisabled(ValueError): pass


def require_offline(transport):
    from .transport import OfflineTransport
    if type(transport) is not OfflineTransport:
        raise ExternalExecutionDisabled('external_provider_transport_disabled')
