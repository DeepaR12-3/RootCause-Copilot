"""Split documents into overlapping chunks, keeping track of the nearest heading."""
import re
from dataclasses import dataclass

MAX_WORDS = 160
OVERLAP_WORDS = 30


@dataclass
class Chunk:
    position: int
    heading: str | None
    text: str


def chunk_document(text: str, max_words: int = MAX_WORDS, overlap: int = OVERLAP_WORDS) -> list[Chunk]:
    """Split on headings first, because a section is the most natural unit of meaning,
    then cut long sections into overlapping windows so sentences near a cut stay searchable."""
    sections: list[tuple[str | None, str]] = []
    heading, buffer = None, []
    for line in text.splitlines():
        match = re.match(r"^#{1,6}\s+(.*)", line)
        if match:
            if "".join(buffer).strip():
                sections.append((heading, "\n".join(buffer).strip()))
            heading, buffer = match.group(1).strip()[:255], []
        else:
            buffer.append(line)
    if "".join(buffer).strip():
        sections.append((heading, "\n".join(buffer).strip()))

    chunks: list[Chunk] = []
    for section_heading, body in sections:
        words = body.split()
        start = 0
        while start < len(words):
            piece = " ".join(words[start:start + max_words])
            chunks.append(Chunk(len(chunks), section_heading, piece))
            if start + max_words >= len(words):
                break
            start += max_words - overlap
    return chunks
