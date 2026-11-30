"""Publish the live demo to a Hugging Face Space (Docker).

One-time:  python deploy/hf_login.py      (paste a WRITE token; input is hidden)
Then:      python deploy/deploy_hf.py [space-name]

The Space runs the repository's own Dockerfile with BOLBAHI_SANDBOX=1, so every
visitor gets a private demo group. Add SARVAM_API_KEY yourself as a Space secret.
"""

import sys
from pathlib import Path

from huggingface_hub import HfApi

ROOT = Path(__file__).resolve().parent.parent
name = sys.argv[1] if len(sys.argv) > 1 else "bolbahi"

api = HfApi()
user = api.whoami()["name"]
repo_id = f"{user}/{name}"
api.create_repo(repo_id, repo_type="space", space_sdk="docker", private=False, exist_ok=True)
for k, v in {"BOLBAHI_SANDBOX": "1", "PORT": "8080", "SARVAM_DAILY_LIMIT_RUPEES": "25"}.items():
    api.add_space_variable(repo_id, k, v)
api.upload_folder(
    repo_id=repo_id, repo_type="space", folder_path=str(ROOT),
    allow_patterns=["Dockerfile", "requirements.txt", "pyproject.toml", "LICENSE",
                    "bolbahi/**", "web/**", "tests/**"],
    ignore_patterns=["**/__pycache__/**", "**/*.pyc"],
    commit_message="Deploy BolBahi",
)
api.upload_file(repo_id=repo_id, repo_type="space",
                path_or_fileobj=str(ROOT / "deploy" / "huggingface" / "README.md"),
                path_in_repo="README.md", commit_message="Space card")
sub = f"{user}-{name}".lower().replace("_", "-").replace(".", "-")
print(f"Space:     https://huggingface.co/spaces/{repo_id}")
print(f"Live link: https://{sub}.hf.space")
