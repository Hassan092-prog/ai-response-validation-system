"""Splits documents into overlapping, sentence-aligned chunks for the vector store."""
import re

from backend.core import config


def chunk_text(text: str, chunk_size: int = config.CHUNK_SIZE, overlap: int = config.CHUNK_OVERLAP) -> list[str]:
    """Packs whole sentences into chunks of at most `chunk_size` words.

    Each new chunk starts with the last few whole sentences of the previous one (up to
    `overlap` words), so a fact that falls on a boundary appears in both chunks.
    Sentences are never cut in half, which keeps each chunk's meaning (and embedding)
    coherent.

    Edge cases:
    - A single sentence longer than `chunk_size` becomes its own oversized chunk.
    - Text without . ! or ? is treated as one sentence.
    - Sizes are counted in words, not model tokens (see the note in core/config.py).
    """
    # Split after ., ! or ? followed by whitespace. The lookbehind (?<=...) keeps the
    # punctuation attached to its sentence.
    sentences = re.split(r'(?<=[.!?])\s+', text)

    chunks = []
    current_chunk = []
    current_length = 0  # words in current_chunk

    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue

        sentence_length = len(sentence.split())

        # Close the current chunk if this sentence would push it over the limit.
        if current_length + sentence_length > chunk_size and current_chunk:
            chunks.append(" ".join(current_chunk))

            # Carry over trailing whole sentences, newest first, while they fit in `overlap`.
            overlap_chunk = []
            overlap_length = 0
            for prev_sentence in reversed(current_chunk):
                prev_len = len(prev_sentence.split())
                if overlap_length + prev_len <= overlap:
                    overlap_chunk.insert(0, prev_sentence)
                    overlap_length += prev_len
                else:
                    break

            current_chunk = overlap_chunk
            current_length = overlap_length

        current_chunk.append(sentence)
        current_length += sentence_length

    if current_chunk:
        chunks.append(" ".join(current_chunk))

    # Nothing was produced (for example the text was only whitespace between sentences):
    # return the original text as a single chunk.
    if not chunks and text:
        return [text]

    return chunks
