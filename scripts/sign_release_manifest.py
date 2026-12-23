import argparse
import hashlib
import json
import shutil
from pathlib import Path

from pgpy import PGPKey, PGPSignature
from pgpy.constants import HashAlgorithm


EXPECTED_FINGERPRINT = "0C8FA55396F256282194542D7656D4CB3357D9B7"


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--release-root", required=True)
    parser.add_argument("--private-key", required=True)
    parser.add_argument("--public-key", required=True)
    package = Path(__file__).resolve().parents[1] / "frontend" / "package.json"
    parser.add_argument("--version", default=json.loads(package.read_text(encoding="utf-8"))["version"])
    args = parser.parse_args()

    release_root = Path(args.release_root).resolve()
    private_key, _ = PGPKey.from_blob(Path(args.private_key).read_text(encoding="utf-8"))
    public_key, _ = PGPKey.from_blob(Path(args.public_key).read_text(encoding="utf-8"))
    if str(private_key.fingerprint) != EXPECTED_FINGERPRINT:
        raise SystemExit(f"private fingerprint mismatch: {private_key.fingerprint}")
    if str(public_key.fingerprint) != EXPECTED_FINGERPRINT:
        raise SystemExit(f"public fingerprint mismatch: {public_key.fingerprint}")

    manifest_name = f"HXY-Tool-{args.version}-SHA256SUMS.txt"
    signature_name = manifest_name + ".asc"
    public_name = "HXY_release_signing_public.asc"
    manifest_path = release_root / manifest_name
    signature_path = release_root / signature_name
    public_path = release_root / public_name
    shutil.copyfile(args.public_key, public_path)

    excluded = {manifest_name, signature_name}
    files = sorted(
        (path for path in release_root.rglob("*") if path.is_file() and path.name not in excluded),
        key=lambda path: path.relative_to(release_root).as_posix().lower(),
    )
    lines = [f"{hash_file(path)}  {path.relative_to(release_root).as_posix()}" for path in files]
    manifest_text = "\n".join(lines) + "\n"
    manifest_path.write_text(manifest_text, encoding="utf-8", newline="\n")

    signature = private_key.sign(manifest_text, detached=True, hash=HashAlgorithm.SHA256)
    signature_path.write_text(str(signature), encoding="ascii", newline="\n")
    parsed_signature = PGPSignature.from_blob(signature_path.read_text(encoding="ascii"))
    if not public_key.verify(manifest_text, parsed_signature):
        raise SystemExit("release manifest signature verification failed")

    print(json.dumps({
        "fingerprint": EXPECTED_FINGERPRINT,
        "manifest": str(manifest_path),
        "signature": str(signature_path),
        "public_key": str(public_path),
        "file_count": len(files),
        "manifest_sha256": hash_file(manifest_path),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
