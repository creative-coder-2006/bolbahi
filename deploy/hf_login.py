"""Sign this computer in to Hugging Face (needed once, to publish the live demo).

    python deploy/hf_login.py

Paste a token with WRITE permission from https://huggingface.co/settings/tokens
The input is hidden; the token is saved in your user profile, not in this project.
"""

from getpass import getpass

from huggingface_hub import login, whoami

token = getpass("Paste your Hugging Face WRITE token (hidden), then press Enter: ").strip()
login(token=token, add_to_git_credential=False)
print("Signed in as:", whoami()["name"])
