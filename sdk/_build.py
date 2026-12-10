"""Small dependency-free PEP 517 wheel builder for this pure Python SDK."""
from pathlib import Path
import base64, csv, hashlib, io, zipfile
NAME='razor_financial_sdk'
VERSION='0.1.0'
DIST=f'{NAME}-{VERSION}.dist-info'
METADATA=f'Metadata-Version: 2.1\nName: razor-financial-sdk\nVersion: {VERSION}\nSummary: Scoped REST SDK for Razor\nRequires-Python: >=3.11\n\n'
WHEEL='Wheel-Version: 1.0\nGenerator: razor-stdlib-build-v1\nRoot-Is-Purelib: true\nTag: py3-none-any\n'


def get_requires_for_build_wheel(config_settings=None):return []
def prepare_metadata_for_build_wheel(metadata_directory,config_settings=None):
    root=Path(metadata_directory)/DIST;root.mkdir(exist_ok=True)
    (root/'METADATA').write_text(METADATA);(root/'WHEEL').write_text(WHEEL)
    return DIST

def build_wheel(wheel_directory,config_settings=None,metadata_directory=None):
    filename=f'{NAME}-{VERSION}-py3-none-any.whl'
    files={str(p.relative_to(Path(__file__).parent/'src')):p.read_bytes()
           for p in (Path(__file__).parent/'src'/'razor_sdk').rglob('*')
           if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc'}
    files.update({f'{DIST}/METADATA':METADATA.encode(),f'{DIST}/WHEEL':WHEEL.encode()})
    record=io.StringIO();writer=csv.writer(record,lineterminator='\n')
    for name,body in sorted(files.items()):
        h=base64.urlsafe_b64encode(hashlib.sha256(body).digest()).rstrip(b'=').decode()
        writer.writerow([name,'sha256='+h,len(body)])
    writer.writerow([f'{DIST}/RECORD','','']);files[f'{DIST}/RECORD']=record.getvalue().encode()
    with zipfile.ZipFile(Path(wheel_directory)/filename,'w',compression=zipfile.ZIP_DEFLATED) as wheel:
        for name,body in sorted(files.items()):wheel.writestr(name,body)
    return filename
