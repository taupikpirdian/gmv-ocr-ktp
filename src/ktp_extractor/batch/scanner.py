"""Metadata-only, deterministic per-directory discovery. No image decoding or manifest persistence."""
from dataclasses import dataclass, field
from collections import Counter
import hashlib
import os
from pathlib import Path
from typing import Iterator
from ktp_extractor.models.batch_job import BatchJob


@dataclass
class ScanStats:
    supported_files: int = 0
    unsupported_files: int = 0
    hidden_entries: int = 0
    symbolic_links: int = 0
    total_file_size_bytes: int = 0
    errors: Counter = field(default_factory=Counter)
    limit_reached: bool = False

    def safe_dict(self) -> dict:
        return {"supported_files":self.supported_files,"unsupported_files":self.unsupported_files,
                "hidden_entries":self.hidden_entries,"symbolic_links":self.symbolic_links,
                "total_file_size_bytes":self.total_file_size_bytes,"errors":dict(self.errors),
                "limit_reached":self.limit_reached}


class DirectoryScanner:
    def __init__(self,root: Path,recursive: bool = True,extensions: tuple[str,...] = (".jpg",".jpeg",".png"),
                 exclude: tuple[Path,...] = (),limit: int | None = 100):
        self.root=Path(root)
        if self.root.is_symlink() or not self.root.is_dir():raise ValueError("INPUT_DIRECTORY_UNAVAILABLE")
        self.root=self.root.resolve()
        self.exclude=tuple(Path(p).resolve() for p in exclude)
        if any(self.root.is_relative_to(p) for p in self.exclude):raise ValueError("INPUT_IS_OUTPUT_DIRECTORY")
        if limit is not None and (isinstance(limit,bool) or not isinstance(limit,int) or limit<1):raise ValueError("INVALID_LIMIT")
        self.limit=limit;self.recursive=recursive;self.extensions=extensions;self.stats=ScanStats()

    def document_id(self,path: Path) -> str:
        relative=path.relative_to(self.root).as_posix()
        return "doc_"+hashlib.sha256(("path-v1\0"+str(self.root)+"\0"+relative).encode()).hexdigest()[:24]

    def discover(self) -> Iterator[BatchJob]:
        self.stats=ScanStats();self.signature=hashlib.sha256()
        stack=[iter([self.root])]
        sequence=0
        while stack:
            try:directory=next(stack[-1])
            except StopIteration:
                stack.pop();continue
            if any(directory.is_relative_to(p) for p in self.exclude):continue
            try:
                with os.scandir(directory) as iterator:
                    entries=sorted(iterator,key=lambda e:(e.name.casefold(),e.name))
            except OSError:
                self.stats.errors["DIRECTORY_ACCESS_ERROR"]+=1;continue
            children=[]
            for entry in entries:
                if entry.name.startswith("."):
                    self.stats.hidden_entries+=1;continue
                try:
                    if entry.is_symlink():self.stats.symbolic_links+=1;continue
                    path=Path(entry.path)
                    if any(path.is_relative_to(p) for p in self.exclude):continue
                    if entry.is_dir(follow_symlinks=False):
                        if self.recursive:children.append(path)
                        continue
                    if not entry.is_file(follow_symlinks=False):continue
                    if path.suffix.lower() not in self.extensions:
                        self.stats.unsupported_files+=1;continue
                    metadata=entry.stat(follow_symlinks=False)
                    size=metadata.st_size
                except OSError:
                    self.stats.errors["FILE_METADATA_ERROR"]+=1;continue
                sequence+=1;self.stats.supported_files+=1;self.stats.total_file_size_bytes+=size
                document_id=self.document_id(path)
                self.signature.update(f"{document_id}:{size}:{metadata.st_mtime_ns}".encode())
                yield BatchJob(sequence,document_id,path)
                if self.limit is not None and sequence>=self.limit:
                    self.stats.limit_reached=True;return
            if children:stack.append(iter(children))

    def count(self) -> ScanStats:
        for _ in self.discover():pass
        return self.stats
