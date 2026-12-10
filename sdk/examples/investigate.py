"""Separate investigator process: retrieve actual case, frozen timeline and verified export."""
import json
from razor_sdk import InvestigatorClient,verify_package
from common import arguments,credentials
p=arguments('Investigate a scoped local financial incident')
p.add_argument('--case-id');p.add_argument('--output',type=__import__('pathlib').Path)
a=p.parse_args();client=InvestigatorClient(a.url,credentials(a.credentials),allow_local_http=True)
client.sync()
if not a.case_id:print(client.cases())
else:
    detail=client.case(a.case_id);print(detail);timeline=client.timeline(a.case_id);print(timeline)
    if a.output:
        package=client.prepare_package(a.case_id,expected_version=detail['case']['version'],request_key='example-package',
            cutoff_at=timeline['cutoff_at'],cutoff_sequence=timeline['watermark'])
        bundle=client.package(a.case_id,package['package_id'])['package']
        result=verify_package(bundle,expected_digest=package['package']['content_digest'])
        if not result['valid']:raise SystemExit('Evidence integrity verification failed')
        with a.output.open('x') as out:json.dump(bundle,out,indent=2)
        print(result)
