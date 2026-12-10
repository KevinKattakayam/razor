"""Offline package integrity verification, no database or credentials required."""
import argparse
import json
from pathlib import Path
from .codec import MAX_BYTES
from .packages import verify


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('package',type=Path);parser.add_argument('--expected-digest')
    args=parser.parse_args()
    with args.package.open('rb') as stream:raw=stream.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:result={'valid':False,'reason':'package_too_large'}
    else:
        def unique(items):
            data={}
            for key,value in items:
                if key in data:raise ValueError('duplicate_json_key')
                data[key]=value
            return data
        try:result=verify(json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError('nonfinite'))),args.expected_digest)
        except ValueError:result={'valid':False,'reason':'malformed_json'}
    print(json.dumps(result,indent=2));return 0 if result['valid'] else 1


if __name__=='__main__':raise SystemExit(main())
