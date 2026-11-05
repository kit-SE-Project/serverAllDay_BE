"""Install project-local Windows runtimes without changing global PATH or services."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
import subprocess
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / '.local/windows-dev'
DOWNLOADS = LOCAL / 'downloads'
TOOLS = LOCAL / 'tools'


def read_url(url):
    request = urllib.request.Request(url, headers={'User-Agent': 'ServerAllDay-local-setup'})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def install(spec):
    name, url = spec['name'], spec['url']
    archive = DOWNLOADS / (name + '.zip')
    expected, algorithm = spec.get('checksum'), spec.get('algorithm', 'sha256')
    if archive.exists() and expected:
        if hashlib.new(algorithm, archive.read_bytes()).hexdigest() != expected:
            raise RuntimeError('Cached archive checksum mismatch: ' + name)
    if not archive.exists():
        partial = archive.with_suffix('.zip.part')
        subprocess.run(['curl.exe', '--silent', '--show-error', '--location', '--fail',
                        '--retry', '2', '--connect-timeout', '20', '--max-time', '900',
                        '--output', str(partial), url], check=True)
        actual = hashlib.new(algorithm, partial.read_bytes()).hexdigest()
        if expected and actual != expected:
            raise RuntimeError('Downloaded archive checksum mismatch: ' + name)
        os.replace(partial, archive)
    destination = TOOLS / name
    destination.mkdir(parents=True, exist_ok=True)
    extracted = 0
    with zipfile.ZipFile(archive) as package:
        for entry in package.infolist():
            parts = Path(entry.filename.replace('\\', '/')).parts
            if len(parts) < 2 or entry.is_dir():
                continue
            relative = Path(*parts[1:])
            if name == 'postgres' and relative.parts[0] not in {'bin', 'lib', 'share', 'include'}:
                continue
            target = destination / relative
            if not target.resolve().is_relative_to(destination.resolve()):
                raise RuntimeError('Unsafe archive path')
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists() or target.stat().st_size != entry.file_size:
                with package.open(entry) as source, target.open('wb') as output:
                    while block := source.read(1024 * 1024):
                        output.write(block)
            extracted += 1
    result = {**spec, 'path': str(destination), 'archive_sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
              'archive_bytes': archive.stat().st_size, 'extracted_files': extracted}
    print(json.dumps({'installed': name, 'version': spec['version'], 'files': extracted}), flush=True)
    return result


def main():
    if os.name != 'nt':
        raise RuntimeError('This tool installs Windows runtimes only')
    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    TOOLS.mkdir(parents=True, exist_ok=True)
    manifest = LOCAL / 'toolchain.json'
    if manifest.exists():
        specs = list(json.loads(manifest.read_text(encoding='utf-8')).values())
    else:
        release = json.loads(read_url('https://api.github.com/repos/adoptium/temurin21-binaries/releases/latest'))
        asset = next(a for a in release['assets'] if 'jdk_x64_windows_hotspot' in a['name'] and a['name'].endswith('.zip'))
        checksum_asset = next(a for a in release['assets'] if a['name'] == asset['name'] + '.sha256.txt')
        java_checksum = read_url(checksum_asset['browser_download_url']).decode().split()[0]
        maven_url = 'https://downloads.apache.org/maven/maven-3/3.9.16/binaries/apache-maven-3.9.16-bin.zip'
        specs = [
        {'name': 'node', 'version': '22.14.0',
         'url': 'https://nodejs.org/download/release/v22.14.0/node-v22.14.0-win-x64.zip',
         'checksum': '55b639295920b219bb2acbcfa00f90393a2789095b7323f79475c9f34795f217'},
        {'name': 'maven', 'version': '3.9.16', 'url': maven_url, 'algorithm': 'sha512',
         'checksum': read_url(maven_url + '.sha512').decode().split()[0]},
        {'name': 'jdk', 'version': release['tag_name'], 'url': asset['browser_download_url'], 'checksum': java_checksum},
        {'name': 'postgres', 'version': '16.15-1',
         'url': 'https://get.enterprisedb.com/postgresql/postgresql-16.15-1-windows-x64-binaries.zip'},
        ]
    results = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for future in as_completed([pool.submit(install, spec) for spec in specs]):
            result = future.result()
            results[result['name']] = result
    (LOCAL / 'toolchain.json').write_text(json.dumps(results, indent=2) + '\n', encoding='utf-8')
    print('Project-local toolchain ready', flush=True)


if __name__ == '__main__':
    main()
