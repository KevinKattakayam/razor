"""Examples load only one role file per process; never log its contents."""
import argparse,json,stat
from pathlib import Path
from razor_sdk import Credentials


def arguments(description):
    p=argparse.ArgumentParser(description=description)
    p.add_argument('--url',default='http://127.0.0.1:8000');p.add_argument('--credentials',type=Path,required=True)
    return p

def credentials(path):
    if path.stat().st_mode & 0o077:raise SystemExit('Credential file must be owner-only')
    return Credentials(**json.loads(path.read_text()))
