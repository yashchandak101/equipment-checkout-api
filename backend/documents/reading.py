"""From a file to passages: a few paragraphs each, with the heading and page they came from."""

import re
from collections.abc import Iterable, Iterator
from io import BytesIO
from typing import NamedTuple
from zipfile import BadZipFile, ZipFile

from docx import Document as WordFile
from docx.opc.exceptions import PackageNotFoundError
from docx.table import Table
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from .models import Document

MOST_PAGES = 500
MOST_PASSAGES = 2000
# A Word file is a zip file. A small one can hold gigabytes, and nobody makes those by accident.
MOST_UNPACKED = 200 * 1024 * 1024
# Long enough to make sense alone, and short enough to be about one thing.
LONGEST = 1000
# The end of one passage is also the start of the next, or an answer could be cut in half.
REPEATED = 200


class CannotRead(Exception):
    """The message is for the person who added the file."""


class Block(NamedTuple):
    """A paragraph or a heading, in the order of the document."""

    text: str
    page: int | None = None
    is_heading: bool = False


class Draft(NamedTuple):
    text: str
    page: int | None
    heading: str


def read(content: bytes, kind: str) -> tuple[list[Draft], int | None]:
    """The passages, and how many pages there are."""
    pages = None
    if kind == Document.Kind.PDF:
        blocks, pages = blocks_of_pdf(content)
    elif kind == Document.Kind.WORD:
        blocks = list(blocks_of_word(content))
    else:
        blocks = list(blocks_of_text(content))
    passages = list(passages_of(blocks))
    if not passages:
        raise CannotRead("There's no text in it. Pictures of text can't be read yet.")
    if len(passages) > MOST_PASSAGES:
        raise CannotRead("It's too long. Split it into several files.")
    return passages, pages


def blocks_of_pdf(content: bytes) -> tuple[list[Block], int]:
    try:
        reader = PdfReader(BytesIO(content))
        if reader.is_encrypted and not reader.decrypt(""):
            raise CannotRead("It's protected with a password.")
        if len(reader.pages) > MOST_PAGES:
            raise CannotRead(f"It has more than {MOST_PAGES} pages. Split it into several files.")
        blocks = [
            Block(paragraph, number)
            for number, page in enumerate(reader.pages, start=1)
            for paragraph in paragraphs_of(page.extract_text())
        ]
        return blocks, len(reader.pages)
    except (PyPdfError, ValueError, KeyError, RecursionError) as error:
        raise CannotRead("This doesn't look like a PDF file.") from error


def blocks_of_word(content: bytes) -> Iterator[Block]:
    try:
        with ZipFile(BytesIO(content)) as packed:
            if sum(part.file_size for part in packed.infolist()) > MOST_UNPACKED:
                raise CannotRead("There's too much in it. Split it into several files.")
        file = WordFile(BytesIO(content))
    # Broken XML is a SyntaxError.
    except (PackageNotFoundError, BadZipFile, SyntaxError, KeyError, ValueError) as error:
        raise CannotRead("This doesn't look like a Word file (.docx).") from error
    for part in file.iter_inner_content():
        if isinstance(part, Table):
            for row in part.rows:
                yield Block(", ".join(cell.text.strip() for cell in row.cells))
        else:
            style = (part.style.name or "") if part.style else ""
            yield Block(part.text, is_heading=style.startswith(("Heading", "Title")))


def blocks_of_text(content: bytes) -> Iterator[Block]:
    """Plain text, or Markdown."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise CannotRead("This doesn't look like a text file.") from error
    # A paragraph ends with an empty line, or where the next heading starts.
    for paragraph in re.split(r"\n\s*\n|\n(?=#{1,6}\s)", text.replace("\r\n", "\n")):
        lines = paragraph.strip().split("\n")
        if heading := re.fullmatch(r"#{1,6}\s+(.+?)\s*#*", lines[0]):
            yield Block(heading[1], is_heading=True)
            lines = lines[1:]
        # The lines of a list or a table belong together, but each one stays a line.
        yield Block("\n".join(lines))


def paragraphs_of(text: str) -> list[str]:
    """Files know where words are on a page, and not what a paragraph is. So this guesses."""
    # "equip-\nment" is one word.
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text.replace("\x00", ""))
    return [" ".join(part.split()) for part in re.split(r"\n\s*\n", text)]


def passages_of(blocks: Iterable[Block]) -> Iterator[Draft]:
    heading, page, parts = "", None, list[str]()

    def finished() -> Draft:
        return Draft("\n".join(parts), page, heading[:200])

    # Whether there's more in `parts` than what's repeated from the last passage.
    is_new = False
    for block in blocks:
        text = block.text.strip()
        if not text:
            continue
        if block.is_heading:
            if is_new:
                yield finished()
            heading, parts, is_new = text, [], False
            continue
        for piece in pieces_of(text):
            is_full = sum(map(len, parts)) + len(piece) > LONGEST
            # A new page starts a new passage, or the answer would name the wrong page.
            if is_new and (is_full or block.page != page):
                yield finished()
                parts, is_new = [end_of(parts[-1])], False
            if not is_new:
                page = block.page
            parts.append(piece)
            is_new = True
    if is_new:
        yield finished()


def end_of(text: str) -> str:
    """Its last words, and not half of one."""
    return text if len(text) <= REPEATED else text[-REPEATED:].split(" ", 1)[-1]


def pieces_of(text: str) -> Iterator[str]:
    """Cuts something very long after a sentence. If it has none, it cuts wherever it has to."""
    while len(text) > LONGEST:
        end = max(text.rfind(mark, LONGEST // 2, LONGEST) for mark in (". ", "! ", "? ", "\n"))
        end = end + 1 if end > 0 else LONGEST
        yield text[:end].strip()
        text = text[end:].strip()
    if text:
        yield text
