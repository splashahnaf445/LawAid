"""
Private, encrypted storage for case documents (SYS-36, FR-19, NFR-1).

Files are encrypted with the project's DocumentEncryptionService and written under
settings.CASE_DOCUMENTS_DIR, outside every static/media path. db/schema.sql has no
filename column, so the original name is kept in the private reference:

    private://cases/<case_id>/<document_id>.enc?name=<url-quoted original name>

That reference is saved in case_documents.file_url and is never sent to clients.
"""
import os
import uuid
import zipfile
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from django.conf import settings

from core.encryption import DocumentEncryptionService

PDF = 'application/pdf'
JPEG = 'image/jpeg'
PNG = 'image/png'
DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'

ALLOWED_TYPES = {'pdf': PDF, 'jpg': JPEG, 'jpeg': JPEG, 'png': PNG, 'docx': DOCX}


def _looks_like_docx(file_obj) -> bool:
    try:
        with zipfile.ZipFile(file_obj) as archive:
            names = set(archive.namelist())
    except (zipfile.BadZipFile, ValueError, NotImplementedError):
        return False
    return {'[Content_Types].xml', 'word/document.xml'} <= names


def detect_mime_type(file_obj) -> str | None:
    """
    Return the MIME type if the extension is allowed AND the content matches it.
    The Content-Type sent by the browser is never trusted.
    """
    extension = os.path.splitext(file_obj.name or '')[1].lstrip('.').lower()
    expected = ALLOWED_TYPES.get(extension)
    if expected is None:
        return None

    file_obj.seek(0)
    head = file_obj.read(8)
    file_obj.seek(0)
    matches = {
        PDF: lambda: head.startswith(b'%PDF-'),
        JPEG: lambda: head.startswith(b'\xff\xd8\xff'),
        PNG: lambda: head == b'\x89PNG\r\n\x1a\n',
        DOCX: lambda: _looks_like_docx(file_obj),
    }[expected]()
    file_obj.seek(0)
    return expected if matches else None


def _path(case_id, document_id) -> Path:
    # Built only from UUIDs, so user input can never choose a path.
    return Path(settings.CASE_DOCUMENTS_DIR) / str(uuid.UUID(str(case_id))) / f'{uuid.UUID(str(document_id))}.enc'


def save(case_id, document_id, file_obj) -> str:
    """Encrypt and store the file; return the private reference for file_url."""
    file_obj.seek(0)
    ciphertext = DocumentEncryptionService.encrypt_bytes(file_obj.read())
    path = _path(case_id, document_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, 'xb') as target:
            target.write(ciphertext)
    except FileExistsError:
        raise
    except OSError:
        path.unlink(missing_ok=True)  # do not leave a half-written file
        raise
    return f'private://cases/{case_id}/{document_id}.enc?{urlencode({"name": file_obj.name})}'


def delete(case_id, document_id) -> None:
    _path(case_id, document_id).unlink(missing_ok=True)


def read(document) -> bytes:
    """Decrypted content. Raises FileNotFoundError, or ValueError if it cannot be decrypted."""
    return DocumentEncryptionService.read_and_decrypt_file(str(_path(document.case_id, document.id)))


def original_filename(document) -> str:
    """The uploaded file's name (seed rows have none, but use the filename as title)."""
    names = parse_qs(urlsplit(document.file_url).query).get('name')
    return names[0] if names else document.title
