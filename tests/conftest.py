"""Safe regression default: no Internet sockets in pytest, including accidental SDK calls."""
import socket
import pytest


@pytest.fixture(autouse=True)
def deny_external_network(monkeypatch):
    connect=socket.socket.connect
    connect_ex=socket.socket.connect_ex
    def guarded(self,address):
        if self.family in (socket.AF_INET,socket.AF_INET6) and address[0] not in ('127.0.0.1','::1','localhost'):
            raise AssertionError('External networking is prohibited in the safe regression suite')
        return connect(self,address)
    def guarded_ex(self,address):
        if self.family in (socket.AF_INET,socket.AF_INET6) and address[0] not in ('127.0.0.1','::1','localhost'):
            raise AssertionError('External networking is prohibited in the safe regression suite')
        return connect_ex(self,address)
    monkeypatch.setattr(socket.socket,'connect',guarded)
    monkeypatch.setattr(socket.socket,'connect_ex',guarded_ex)
