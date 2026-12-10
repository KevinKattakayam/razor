"""Trusted host bootstrap. Writes separate owner-only role files; prints no secrets."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.phase09c_fixture import provision


def main():
    p=argparse.ArgumentParser();p.add_argument('--directory',type=Path,required=True);args=p.parse_args()
    args.directory.mkdir(parents=True,exist_ok=False);args.directory.chmod(0o700)
    f=provision(args.directory)
    for role in ('agent','principal','investigator'):
        auth=getattr(f,role);file=args.directory/(role+'.json')
        with file.open('x') as out:
            file.chmod(0o600);json.dump(dict(zip(('tenant','subject','secret'),auth)),out)
    print('Created synthetic local database and separate owner-only role files in '+str(args.directory))

if __name__=='__main__':main()
