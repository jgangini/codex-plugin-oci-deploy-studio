"""Fetch and validate the pinned source and assets for direct OCI deployment."""

import hashlib
import re
import tarfile
from pathlib import Path, PurePosixPath
from urllib.parse import quote

import httpx


SHA = re.compile(r"[a-f0-9]{40}")
REPOSITORY = re.compile(r"https://github\.com/([a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+)")
TAG = re.compile(r"v[0-9][a-zA-Z0-9.+-]{0,79}")
MAX_SOURCE_BYTES = 64 * 1024**2
REFERENCE_REPOSITORY = "https://github.com/jgangini/select-ai-analyzer"
REFERENCE_TAG = "v1.0.17"
REFERENCE_SHA = "4f0238c48f1d8db2b3c3cf20f5b4dbc01c8d4828"


def analyzer_reference(release):
    return (release.url, release.tag, release.sha) == (REFERENCE_REPOSITORY, REFERENCE_TAG, REFERENCE_SHA)


class Release:
    def __init__(self, url, tag, folder):
        repo = REPOSITORY.fullmatch(url)
        if not repo or not TAG.fullmatch(tag):
            raise ValueError("Use a GitHub HTTPS repository URL and an exact release tag.")
        self.url, self.tag = url, tag
        self.slug = repo[1]
        self.api = f"https://api.github.com/repos/{self.slug}"
        self.sha = self.json(f"/commits/{quote(tag)}")["sha"]
        reference = self.json(f"/git/ref/tags/{quote(tag)}")["object"]
        for _ in range(5):
            if reference["type"] == "commit":
                break
            if reference["type"] != "tag" or not SHA.fullmatch(reference["sha"]):
                raise ValueError("Unsupported GitHub tag target.")
            reference = self.json(f"/git/tags/{reference['sha']}")["object"]
        if reference["type"] != "commit" or reference["sha"] != self.sha or not SHA.fullmatch(self.sha):
            raise ValueError("GitHub tag resolved inconsistently.")
        metadata = self.json(f"/releases/tags/{quote(tag)}")
        if metadata["draft"] or metadata["tag_name"] != tag:
            raise ValueError("Select a published GitHub release.")
        self.assets = {item["name"]: item for item in metadata["assets"]}
        archive = folder / "source.tar.gz"
        download(f"https://codeload.github.com/{self.slug}/tar.gz/{self.sha}", archive, MAX_SOURCE_BYTES)
        self.root = unpack(archive, folder / "source")

    def json(self, path):
        response = httpx.get(self.api + path, timeout=30)
        response.raise_for_status()
        return response.json()

    def release_assets(self, declarations, directory):
        result = {}
        for declaration in declarations:
            name = declaration["name"]
            if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}", name):
                raise ValueError("Invalid release asset name.")
            asset = self.assets.get(name)
            maximum = declaration["max_bytes"]
            if not asset or not 0 < asset["size"] <= maximum:
                raise ValueError(f"Release asset missing or out of bounds: {name}")
            result[name] = {"name": name, "size": asset["size"]}
            if declaration.get("download"):
                directory.mkdir(exist_ok=True)
                path = directory / name
                digest = asset.get("digest") or ""
                if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
                    raise ValueError(f"GitHub did not publish a SHA-256 for {name}.")
                url = f"{self.url}/releases/download/{quote(self.tag)}/{quote(name)}"
                size, actual = download(url, path, maximum)
                if size != asset["size"] or digest != f"sha256:{actual}":
                    raise ValueError(f"Release asset integrity check failed: {name}")
                result[name].update(path=str(path), sha256=actual)
        return {"assets": result}


def download(url, path, maximum):
    digest = hashlib.sha256()
    size = 0
    with httpx.stream("GET", url, follow_redirects=True, timeout=90) as response:
        response.raise_for_status()
        with path.open("xb") as destination:
            for chunk in response.iter_bytes(chunk_size=1024**2):
                size += len(chunk)
                if size > maximum:
                    raise ValueError("GitHub download exceeds its size limit.")
                digest.update(chunk)
                destination.write(chunk)
    return size, digest.hexdigest()


def worktree_path(root, name):
    path = PurePosixPath(name)
    if not path.parts or path.is_absolute() or ".." in path.parts or ":" in name or "\\" in name:
        raise ValueError("Invalid path in Deploy Studio source.")
    candidate = root.joinpath(*path.parts)
    if not candidate.resolve().is_relative_to(root.resolve()):
        raise ValueError("Release path escapes the project.")
    return candidate


def unpack(archive, root):
    prefix = None
    total = 0
    with tarfile.open(archive, "r:gz") as source:
        for index, member in enumerate(source):
            path = PurePosixPath(member.name)
            worktree_path(root, member.name)
            if prefix is None:
                prefix = path.parts[0]
            total += member.size
            if path.parts[0] != prefix or index >= 10000 or total > 4 * MAX_SOURCE_BYTES:
                raise ValueError("GitHub source archive exceeds its limits.")
            if not (member.isdir() or member.isfile()):
                raise ValueError("Release archive contains a link or special file.")
            for part in path.parts:
                if part.endswith((" ", ".")) or Path(part).is_reserved():
                    raise ValueError("Release archive contains an unsupported filename.")
            destination = root.joinpath(*path.parts[1:])
            if member.isdir():
                destination.mkdir(parents=True, exist_ok=True)
            else:
                destination.parent.mkdir(parents=True, exist_ok=True)
                with destination.open("xb") as target, source.extractfile(member) as data:
                    while chunk := data.read(1024**2):
                        target.write(chunk)
    return root
