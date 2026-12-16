"""Publish the translations, small photos and the PDF as the GitHub release `recipes-bg`, which the site build
downloads: recipe text stays out of git, like ours.zip."""
import io
import os
import subprocess
import zipfile

RELEASE_TAG = "recipes-bg"
REPO = "d3alek/mm"
RELEASE_BASE = f"https://github.com/{REPO}/releases/download/{RELEASE_TAG}"
ZIP_URL = f"{RELEASE_BASE}/recipes-bg.zip"
PDF_NAME = "recepti-medicinskiyat-medium.pdf"
PDF_URL = f"{RELEASE_BASE}/{PDF_NAME}"
THUMB_W, THUMB_H = 360, 240
ZIP_TIME = (2026, 1, 1, 0, 0, 0)  # fixed entry times: same content, same bytes


def thumb(path: str) -> bytes:
    """A small copy of a 3:2 photo from render.fetch_images."""
    from PIL import Image
    im = Image.open(path)
    im = im.resize((THUMB_W, THUMB_H), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, "JPEG", quality=72, optimize=True, progressive=True)
    return out.getvalue()


def build_zip(book: str) -> str:
    """bg/<id>.json and thumbs/<id>.jpg into <book>/recipes-bg.zip; returns its path."""
    path = os.path.join(book, "recipes-bg.zip")
    with zipfile.ZipFile(path + ".part", "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(os.listdir(os.path.join(book, "bg"))):
            if name.endswith(".json"):
                with open(os.path.join(book, "bg", name), "rb") as f:
                    z.writestr(zipfile.ZipInfo(f"bg/{name}", ZIP_TIME), f.read(), zipfile.ZIP_DEFLATED)
        img_dir = os.path.join(book, "img")
        for name in sorted(os.listdir(img_dir)) if os.path.isdir(img_dir) else []:
            z.writestr(zipfile.ZipInfo(f"thumbs/{name}", ZIP_TIME), thumb(os.path.join(img_dir, name)), zipfile.ZIP_STORED)
    os.replace(path + ".part", path)
    return path


def run(book: str):
    path = build_zip(book)
    files = [path]
    pdf = os.path.join(book, PDF_NAME)
    if os.path.exists(pdf):
        files.append(pdf)
    if subprocess.run(["gh", "release", "view", RELEASE_TAG, "-R", REPO], capture_output=True).returncode:
        subprocess.run(["gh", "release", "create", RELEASE_TAG, "-R", REPO, "--title", "Bulgarian recipes",
                        "--notes", "Bulgarian translations of the medicalmedium.com recipes, small photos and the "
                                   "tablet PDF, made by python -m book. The site build downloads recipes-bg.zip."],
                       check=True)
    subprocess.run(["gh", "release", "upload", RELEASE_TAG, *files, "--clobber", "-R", REPO], check=True)
    for f in files:
        print(f"published {os.path.basename(f)}: {os.path.getsize(f) / 1e6:.1f} MB")

