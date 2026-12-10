"""Offline temporary-key authorization demonstration. No provider operations."""
from __future__ import annotations

import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from authorization import AuthorizationRegistry, IntentContract, ProposedAction, SignedContract, sign_contract


def main() -> None:
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    with tempfile.TemporaryDirectory(prefix='razor-authorization-demo-') as temporary:
        registry = AuthorizationRegistry(Path(temporary) / 'registry.sqlite', clock=lambda: now)
        registry.provision_key(tenant='demo', issuer='local-test-issuer', key_id='ephemeral',
                               public_key=public, valid_from=now-timedelta(days=1),
                               valid_until=now+timedelta(days=2))
        contract = IntentContract(
            schema_version='razor-intent-v1', contract_id='local-example', revision=1,
            issuer_id='local-test-issuer', key_id='ephemeral', tenant_id='demo',
            principal_id='example-principal', agent_id='example-agent', audience='razor-local',
            issued_at=now-timedelta(minutes=1), not_before=now-timedelta(minutes=1),
            expires_at=now+timedelta(days=1), currency='INR', max_amount_minor=50000,
            max_cumulative_minor=100000, allowed_actions=('payment',),
            allowed_merchants=('example-merchant',), allowed_beneficiaries=('example-payee',),
            allowed_categories=('grocery',), objective='Buy groceries')
        signed = sign_contract(contract, private)
        registry.register(signed)
        proposed = ProposedAction(
            contract_id='local-example', revision=1, tenant_id='demo',
            principal_id='example-principal', agent_id='example-agent', audience='razor-local',
            action='payment', currency='INR', amount_minor=1200,
            merchant_id='example-merchant', beneficiary_id='example-payee', categories=('grocery',))
        compatible = registry.verify_action(proposed)
        incompatible = registry.verify_action(proposed.model_copy(update={'merchant_id': 'other'}))
        modified = SignedContract.model_validate({**signed.model_dump(),
                                                  'contract': contract.model_copy(update={'max_amount_minor': 90000})})
        try:
            registry.register(modified)
            modified_rejected = False
        except ValueError:
            modified_rejected = True
        registry.transition(tenant='demo', contract_id='local-example', revision=1, state='revoked')
        after_revocation = registry.verify_action(proposed)
        print('registered_digest=' + signed.contract.digest())
        print('compatible_scope=' + str(compatible['authorization_verified']))
        print('incompatible_scope=' + str(incompatible['authorization_verified']))
        print('modified_signature_rejected=' + str(modified_rejected))
        print('revoked_restrictive=' + str(not after_revocation['authorization_verified']))
        print('execution_authorized=' + str(compatible['execution_authorized']))
        assert (compatible['authorization_verified'] and not incompatible['authorization_verified']
                and modified_rejected and not after_revocation['authorization_verified']
                and not compatible['execution_authorized'])


if __name__ == '__main__':
    main()
