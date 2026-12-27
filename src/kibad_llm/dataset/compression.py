"""Publish completed JSONL files and open compressed datasets for reading."""

import bz2
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
import gzip
import importlib
import io
import lzma
from pathlib import Path
import shutil
import tarfile
from tempfile import TemporaryDirectory
from typing import Literal
import zipfile

Compression = Literal["infer", "gzip", "bz2", "xz", "zip", "tar", "zst", None]

_TAR_MODES: dict[str, Literal["w", "w:gz", "w:bz2", "w:xz"]] = {
    ".tar": "w",
    ".gz": "w:gz",
    ".bz2": "w:bz2",
    ".xz": "w:xz",
}


def _infer_compression(path: str | Path) -> Compression:
    """Choose the same compression method for reading and writing a given path.

    Args:
        path: Filename or path to inspect.

    Returns:
        The method for the suffix, or `None` for an unrecognized suffix.
        Both `.xz` and `.lzma` select `xz`.
    """
    p = str(path).lower()
    if p.endswith((".tar.gz", ".tar.bz2", ".tar.xz", ".tar")):
        return "tar"
    if p.endswith(".gz"):
        return "gzip"
    if p.endswith(".bz2"):
        return "bz2"
    if p.endswith((".xz", ".lzma")):
        return "xz"
    if p.endswith(".zip"):
        return "zip"
    if p.endswith(".zst"):
        return "zst"
    return None


def publish_jsonl(partial: Path, output: Path) -> None:
    """Atomically publish completed predictions, keeping the plain JSONL if compression fails.

    Args:
        partial: Closed, uncompressed JSONL file in the output directory.
        output: Final path whose suffix selects the compression format.

    Raises:
        ModuleNotFoundError: Writing a `.zst` file requires the `zstandard` package.
    """
    method = _infer_compression(output)
    if method is None:
        partial.replace(output)
        return

    # Keep the original filename for archive metadata and stage on the same filesystem.
    with TemporaryDirectory(dir=output.parent) as directory:
        staged = Path(directory) / output.name
        if method == "zip":
            with zipfile.ZipFile(staged, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.write(partial, arcname=output.stem)
        elif method == "tar":
            suffix = output.suffix.lower()
            member = output.stem if suffix == ".tar" else Path(output.stem).stem
            with tarfile.open(staged, _TAR_MODES[suffix]) as tf:
                tf.add(partial, arcname=member)
        else:
            if method == "zst":
                opener = importlib.import_module("zstandard").open
            else:
                opener = {"gzip": gzip.open, "bz2": bz2.open, "xz": lzma.open}[method]
            with partial.open("rb") as source, opener(staged, "wb") as target:
                shutil.copyfileobj(source, target)
        staged.replace(output)
    partial.unlink()


@contextmanager
def open_text(
    path: str | Path,
    *,
    encoding: str = "utf-8",
    compression: Compression = "infer",
    archive_member: str | None = None,
    errors: str = "strict",
    newline: str | None = None,
) -> Iterator[io.TextIOBase]:
    """Open a file in text mode with optional decompression.

    Args:
        path: Path to the file to read.
        encoding: Character encoding of the text.
        compression: Set to `None` for plain text or specify a compression method.
            The default `"infer"` recognizes `.gz`, `.bz2`, `.xz`, `.lzma`, `.zip`, `.tar`,
            `.tar.gz`, `.tar.bz2`, `.tar.xz` and `.zst`.
        archive_member: File to read from a ZIP or TAR archive. Omit for single-file archives.
        errors: How to handle decoding errors.
        newline: How to translate line endings when reading.

    Yields:
        A text stream that closes on leaving the context.

    Raises:
        ValueError: The method is unsupported, the archive has no unique default file,
            or the selected TAR member cannot be extracted.
        ModuleNotFoundError: Reading a `.zst` file requires `compression.zstd` or its
            fallback, the `zstandard` package.
    """
    method: Compression = _infer_compression(path) if compression == "infer" else compression

    with ExitStack() as stack:
        if method is None:
            yield stack.enter_context(
                open(path, encoding=encoding, errors=errors, newline=newline)
            )
            return

        if method == "gzip":
            yield stack.enter_context(
                gzip.open(path, "rt", encoding=encoding, errors=errors, newline=newline)
            )
            return

        if method == "bz2":
            yield stack.enter_context(
                bz2.open(path, "rt", encoding=encoding, errors=errors, newline=newline)
            )
            return

        if method == "xz":
            yield stack.enter_context(
                lzma.open(path, "rt", encoding=encoding, errors=errors, newline=newline)
            )
            return

        if method == "zip":
            zf = stack.enter_context(zipfile.ZipFile(path))
            names = [n for n in zf.namelist() if not n.endswith("/")]
            if archive_member is None:
                if len(names) != 1:
                    raise ValueError(
                        f"ZIP must contain exactly one file (found {len(names)}): {names}. "
                        "Pass archive_member=... to select one."
                    )
                archive_member = names[0]
            raw = stack.enter_context(zf.open(archive_member))
            yield stack.enter_context(
                io.TextIOWrapper(raw, encoding=encoding, errors=errors, newline=newline)
            )
            return

        if method == "tar":
            tf = stack.enter_context(tarfile.open(path, mode="r:*"))
            members = [m for m in tf.getmembers() if m.isfile()]
            if archive_member is None:
                if len(members) != 1:
                    names = [m.name for m in members]
                    raise ValueError(
                        f"TAR must contain exactly one file (found {len(names)}): {names}. "
                        "Pass archive_member=... to select one."
                    )
                member = members[0]
            else:
                member = tf.getmember(archive_member)

            extracted = tf.extractfile(member)
            if extracted is None:
                raise ValueError(f"Could not extract {member.name!r} from TAR.")
            raw = stack.enter_context(extracted)
            yield stack.enter_context(
                io.TextIOWrapper(raw, encoding=encoding, errors=errors, newline=newline)
            )
            return

        if method == "zst":
            # 1) Prefer stdlib in Python 3.14+: compression.zstd.open(..., 'rt', ...)
            try:
                zstd = importlib.import_module("compression.zstd")
                yield stack.enter_context(
                    zstd.open(path, "rt", encoding=encoding, errors=errors, newline=newline)
                )
                return
            except ModuleNotFoundError:
                pass

            # 2) Fallback: third-party 'zstandard'
            try:
                zstandard = importlib.import_module("zstandard")
            except ModuleNotFoundError as e:
                raise ModuleNotFoundError(
                    "Reading .zst requires either Python 3.14+ with the optional stdlib "
                    "'compression.zstd' module available, or installing 'zstandard'."
                ) from e

            raw_file = stack.enter_context(open(path, "rb"))
            dctx = zstandard.ZstdDecompressor()
            reader = dctx.stream_reader(raw_file)
            stack.callback(reader.close)
            yield stack.enter_context(
                io.TextIOWrapper(reader, encoding=encoding, errors=errors, newline=newline)
            )
            return

        raise ValueError(f"Unsupported compression={method!r}")
