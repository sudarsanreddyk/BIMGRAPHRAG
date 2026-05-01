import argparse
import os
from pathlib import Path

from huggingface_hub import snapshot_download
from huggingface_hub.errors import GatedRepoError, HfHubHTTPError, RepositoryNotFoundError


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Download a Hugging Face dataset repository snapshot to a local folder."
    )
    parser.add_argument(
        "repo_id",
        help="Dataset repo id, e.g. ServiceNow-AI/SynthCypher",
    )
    parser.add_argument(
        "--out",
        default=str(Path("data")),
        help="Output base directory (default: data)",
    )
    parser.add_argument(
        "--revision",
        default=None,
        help="Optional git revision/branch/tag/commit",
    )
    parser.add_argument(
        "--token",
        default=None,
        help=(
            "Hugging Face token. If omitted, uses env vars in order: "
            "HF_TOKEN, HUGGINGFACE_HUB_TOKEN."
        ),
    )

    args = parser.parse_args()

    base_out = Path(args.out)
    base_out.mkdir(parents=True, exist_ok=True)

    safe_name = args.repo_id.replace("/", "__")
    local_dir = base_out / safe_name

    token = args.token or os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_HUB_TOKEN")

    try:
        path = snapshot_download(
            repo_id=args.repo_id,
            repo_type="dataset",
            local_dir=str(local_dir),
            revision=args.revision,
            token=token,
        )
    except GatedRepoError as exc:
        print(
            "ERROR: This dataset is gated/restricted and requires authentication.\n\n"
            "Fix: either set a token env var or login once with the CLI.\n\n"
            "Option A (recommended): set an env var and re-run:\n"
            "  - Linux/macOS:  export HF_TOKEN=...\n"
            "  - PowerShell:   $env:HF_TOKEN=\"...\"\n\n"
            "Option B: run `huggingface-cli login` and follow prompts.\n"
            "Then re-run this script.\n"
        )
        raise SystemExit(1) from exc
    except HfHubHTTPError as exc:
        message = str(exc)
        if "enable access to public gated repositories" in message.lower():
            print(
                "ERROR: Your Hugging Face token is missing permission for public gated repos.\n\n"
                "Fix (recommended): create or update a token to allow gated access:\n"
                "  1) Go to https://huggingface.co/settings/tokens\n"
                "  2) If using a fine-grained token, enable: 'Access to public gated repositories'\n"
                "     (and ensure it has read access).\n"
                "  3) Re-login with:  .\\.venv\\Scripts\\hf.exe auth login --token <NEW_TOKEN>\n"
                "     or set:         $env:HF_TOKEN=\"<NEW_TOKEN>\"\n\n"
                "Then re-run this script.\n"
            )
            raise SystemExit(1) from exc

        print(
            "ERROR: Hugging Face Hub request failed.\n"
            f"Details: {exc}\n"
        )
        raise SystemExit(1) from exc
    except RepositoryNotFoundError as exc:
        print(
            "ERROR: Repo not found (check spelling) or you don't have access.\n"
            f"Repo: {args.repo_id}\n"
        )
        raise SystemExit(1) from exc

    print(f"Downloaded to: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
