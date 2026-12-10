"""Errors never echo server text, request bodies or credentials."""
class RazorError(Exception):
    def __init__(self, code, *, status=None, reason_code=None, operation_id=None, uncertain=False):
        self.code=code; self.status=status; self.reason_code=reason_code
        self.operation_id=operation_id; self.uncertain=uncertain
        super().__init__(code)

class AuthenticationError(RazorError): pass
class PermissionDenied(RazorError): pass
class InvalidRequest(RazorError): pass
class PolicyDenied(RazorError): pass
class ApprovalRequired(RazorError): pass
class StaleEvidence(RazorError): pass
class IdempotencyConflict(RazorError): pass
class TransportUncertain(RazorError): pass
class MalformedResponse(RazorError): pass
class ServiceUnavailable(RazorError): pass
class RateLimited(RazorError): pass
class UnsupportedOperation(RazorError): pass
