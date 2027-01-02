"""Check public Git paths without logging values, user data or private filenames."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = [
    "app-limits.json", "nested/pictal-plan-review.html",
    "chatgpt-plan/host.json", "chatgpt-plan/registration.json", "nested/catalog-check.json",
    "ozel/sentinel", "alt/ozel/prova", "envanter.json", "inventory.jsonl", "panel-ozeti.json",
    ".env", "backend/.env.local", "client.pem", "client.key", "raw/clip", "intro.mov", "test.mp4",
    "notes.mp3", "media/asset", "qr.png", "film.dump", "cache/app.db", ".npmrc", "credentials.json",
    "kurallar/index.html", "docs/KARARLAR.md", "backups/son", "projects/demo/file",
    "frontend/src/brand-local/brand/LICENSE", "brand/pictal-symbol-ink.svg", "Pictal Brand Kit/file",
    "font.woff2", "font.ttf", "pitch.pptx", "Pictal-Production-History.md",
    "Pictal-Production-History.html", "reports-copy/production-history.json", "Pictal-History-Preview.png",
    "catalog.json", "known-history.json", "studio-pilot.json",
    "pilot/videos/label.json", "manual-pilot-sample.json",
    "pilot-link-sample-archive.json", "result-pilot-sample.json", "compose.private.yaml", "compose.override.yml",
    "takes/file.json", "import.json", "drafts/tmp", "incoming/tmp", "existing.json", "initial-locations.json", "sample-takes.json",
    "provider-checks/access.json", "provider-checks/quotes.json", "record-prep/pilot-v2.json", "Pictal Access.app/Contents/Info.plist",
    "Pictal-Access.html", "Pictal-Verified.png", "Pictal-Mapping.json", "Pictal-Pilot.json",
    "Deneme_Defteri.json", "receipts/test.json", "sample-drafts.jsonl", "library/local.note",
    "collection-input/shot", "collected/view/result", "collection.json", "assignments.json",
    "agent-validation-demo/windows.json", "sample.prediction.json",
    "validation-watch/status.json", "bank/private.npz", "sig/example.npy",
    "action-review-demo/inputs.json", "private/action-proof-example.json",
    "repair-lessons.json", "repair-coverage.json", "repair-corrections.json", "repair-agents.json", "repair-event.json", "provider-jobs.json", "Pictal History.app/Contents/Info.plist",
]


def git(*args, data=None):
    proc = subprocess.run(["git", *args], cwd=ROOT, input=data, capture_output=True)
    if proc.returncode and not (args[0] == "check-ignore" and proc.returncode == 1):
        raise SystemExit("Git denetimi tamamlanamadı.")
    return proc.stdout


def ignored(paths):
    result = git("check-ignore", "--no-index", "--stdin", "-z", data=b"\x00".join(paths) + b"\x00")
    return set(result.split(b"\x00")) - {b""}


if __name__ == "__main__":
    if len(ignored([s.encode() for s in SAMPLES])) != len(SAMPLES):
        raise SystemExit("Özel dosya dışlama kurallarını kontrol edin.")
    # Check both the index and all reachable versions on the current branch.
    paths = set(git("ls-files", "-z").split(b"\x00"))
    for commit in git("rev-list", "HEAD").splitlines():
        paths.update(git("ls-tree", "-r", "--name-only", "-z", commit.decode()).split(b"\x00"))
    paths.discard(b"")
    if ignored(paths):
        raise SystemExit("Dışlanmış bir yol geçmişte veya dizinde. Gönderimi durdurun.")
    print(f"{len(SAMPLES)} dışlama örneği ve {len(paths)} Git yolu doğrulandı.", flush=True)
    for extra in (["--log-opts=HEAD"], ["--pre-commit", "--staged"]):
        subprocess.run(["gitleaks", "git", "--redact", "--no-banner", *extra], check=True, cwd=ROOT)
