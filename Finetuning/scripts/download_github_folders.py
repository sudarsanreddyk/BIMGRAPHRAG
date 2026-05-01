import argparse
import os
import stat
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path


def _run(cmd: list[str], cwd: Path) -> None:
    subprocess.run(cmd, cwd=str(cwd), check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def _git_available() -> bool:
    return shutil.which("git") is not None


def _download_zip(repo_url: str, branch: str, dest_zip: Path) -> None:
    zip_url = f"{repo_url.rstrip('/')}/archive/refs/heads/{branch}.zip"
    with urllib.request.urlopen(zip_url) as response, open(dest_zip, "wb") as out:
        shutil.copyfileobj(response, out)


def _repo_name(repo_url: str) -> str:
    return repo_url.rstrip("/").split("/")[-1]


def _copy_folder(source: Path, dest: Path) -> None:
    if not source.exists() or not source.is_dir():
        raise FileNotFoundError(f"Expected folder not found: {source}")

    # Windows/OneDrive can keep handles or mark files read-only.
    # Prefer merging/overwriting in place instead of deleting the whole folder.
    def _copy2_make_writable(src: str, dst: str) -> str:
        if os.path.exists(dst):
            try:
                mode = os.stat(dst).st_mode
                os.chmod(dst, mode | stat.S_IWRITE)
            except OSError:
                pass
        return shutil.copy2(src, dst)

    dest.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, dest, dirs_exist_ok=True, copy_function=_copy2_make_writable)


def download_folders(repo_url: str, branch: str, folders: list[str], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="github_folders_") as tmp:
        tmp_path = Path(tmp)

        if _git_available():
            repo_path = tmp_path / "repo"
            print("Using git sparse-checkout...")
            _run(
                [
                    "git",
                    "clone",
                    "--filter=blob:none",
                    "--no-checkout",
                    "--depth",
                    "1",
                    "--branch",
                    branch,
                    repo_url,
                    str(repo_path),
                ],
                cwd=tmp_path,
            )
            _run(["git", "sparse-checkout", "init", "--cone"], cwd=repo_path)
            _run(["git", "sparse-checkout", "set", *folders], cwd=repo_path)
            _run(["git", "checkout"], cwd=repo_path)

            for folder in folders:
                src = repo_path / folder
                dst = out_dir / folder
                print(f"Copying {folder} -> {dst}")
                _copy_folder(src, dst)
            return

        print("git not found; falling back to downloading repo ZIP (downloads full repo).")
        zip_path = tmp_path / "repo.zip"
        _download_zip(repo_url, branch, zip_path)

        extract_path = tmp_path / "unzipped"
        extract_path.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(extract_path)

        root = extract_path / f"{_repo_name(repo_url)}-{branch}"
        for folder in folders:
            src = root / folder
            dst = out_dir / folder
            print(f"Copying {folder} -> {dst}")
            _copy_folder(src, dst)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Download specific folders from a GitHub repo into a local output directory. "
            "Uses git sparse-checkout if git is available, otherwise falls back to a ZIP download."
        )
    )
    parser.add_argument(
        "--repo-url",
        default="https://github.com/endeavorXx/Mind-the-Query",
        help="GitHub repository URL.",
    )
    parser.add_argument(
        "--branch",
        default="main",
        help="Branch name (default: main).",
    )
    parser.add_argument(
        "--out",
        default="data",
        help="Output directory (default: data).",
    )
    parser.add_argument(
        "--folders",
        nargs="+",
        default=["Automated_Validated_Datasets", "Manually_Validated_Datasets"],
        help="One or more repo-relative folder paths to download.",
    )

    args = parser.parse_args()

    try:
        download_folders(
            repo_url=args.repo_url,
            branch=args.branch,
            folders=list(args.folders),
            out_dir=Path(args.out),
        )
    except subprocess.CalledProcessError as exc:
        output = exc.stdout.decode("utf-8", errors="replace") if exc.stdout else ""
        print("ERROR: Command failed:")
        print(" ".join(exc.cmd) if isinstance(exc.cmd, list) else str(exc.cmd))
        if output:
            print(output)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}")
        return 1

    print(f"Done. Output in: {Path(args.out).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
