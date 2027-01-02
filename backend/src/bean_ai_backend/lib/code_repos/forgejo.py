import asyncio
import io
import tarfile
from dataclasses import dataclass

from ..forgejo.client import ForgejoClient, TooLarge, TreeEntry
from .base import RepoError, RepoFile, repo_path

MAX_ARCHIVE_BYTES = 25_000_000
MAX_SEARCHED_FILE_BYTES = 1_000_000
MAX_SEARCHED_TOTAL_BYTES = 50_000_000


@dataclass(frozen=True)
class SearchHit:
    path: str
    line: int
    text: str


@dataclass(frozen=True)
class ForgejoRepoSource:
    """A repository on Forgejo, read at one commit, as bean-bot."""

    client: ForgejoClient
    owner: str
    repo: str
    sha: str  # a commit sha, so every read in one tool call sees the same tree

    async def read_file(self, path: str, max_bytes: int) -> RepoFile:
        clean = str(repo_path(path))
        if clean == ".":
            raise RepoError("That's the repository root. Pass the path of a file.")
        contents = await self.client.get_contents(
            self.owner, self.repo, clean, self.sha
        )
        if contents is None:
            raise RepoError(
                f"{path!r} is not found. Pass the path of an existing file."
            )
        if contents.type != "file":
            what = {
                "dir": "a directory",
                "symlink": "a symlink",
                "submodule": "a submodule",
            }
            raise RepoError(
                f"{path!r} is {what.get(contents.type, contents.type)}. Pass the path of a file."
            )
        data = await self.client.read_raw(
            self.owner, self.repo, clean, self.sha, max_bytes
        )
        return RepoFile(data=data, size=contents.size)

    async def list_files(self, max_entries: int) -> tuple[list[TreeEntry], int]:
        """Every entry of the tree (up to max_entries), and how many there are in all."""
        return await self.client.get_tree(self.owner, self.repo, self.sha, max_entries)

    async def search(
        self, query: str, under: str, max_hits: int
    ) -> tuple[list[SearchHit], bool]:
        """Lines containing `query` (case-insensitive, literal) in text files under `under`.

        Returns (hits, more): `more` is True when there were more than max_hits. Reads the whole
        repo as one tar.gz in memory and extracts nothing to disk. Skips binary files and files
        over 1 MB.
        """
        prefix = str(repo_path(under))
        prefix = "" if prefix == "." else prefix + "/"
        try:
            archive = await self.client.get_archive(
                self.owner, self.repo, self.sha, MAX_ARCHIVE_BYTES
            )
        except TooLarge:
            raise RepoError(
                f"The repository is over {MAX_ARCHIVE_BYTES // 1_000_000} MB as an archive, too big "
                f"to search. Use list_files and read_file instead."
            ) from None
        return await asyncio.to_thread(
            _search_archive, archive, query, prefix, max_hits
        )


def _search_archive(
    archive: bytes, query: str, prefix: str, max_hits: int
) -> tuple[list[SearchHit], bool]:
    needle = query.casefold()
    hits: list[SearchHit] = []
    read = 0
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        for member in tar:
            if not member.isfile() or member.size > MAX_SEARCHED_FILE_BYTES:
                continue
            # Entries are <repo>/<path>; drop the top directory.
            path = member.name.partition("/")[2]
            if not path.startswith(prefix):
                continue
            read += member.size
            if read > MAX_SEARCHED_TOTAL_BYTES:
                break
            handle = tar.extractfile(member)
            if handle is None:
                continue
            data = handle.read()
            if b"\0" in data[:8192]:
                continue  # binary
            for number, line in enumerate(
                data.decode("utf-8", "replace").splitlines(), 1
            ):
                if needle in line.casefold():
                    if len(hits) == max_hits:
                        return hits, True
                    hits.append(SearchHit(path, number, line.strip()[:200]))
    return hits, False
