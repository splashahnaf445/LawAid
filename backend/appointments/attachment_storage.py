"""
Encrypted storage for chat attachments (SYS-32, NFR-1).

Files are encrypted with core.encryption and written outside MEDIA_ROOT, so no URL serves
them. The path is built only from ids; the original name lives in messages.attachment_name.
"""
import io
import os
import zipfile

from django.conf import settings

from core.encryption import DocumentEncryptionService

MIME_TYPES = {
    'pdf': 'application/pdf',
    'jpg': 'image/jpeg',
    'jpeg': 'image/jpeg',
    'png': 'image/png',
    'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
}
_SIGNATURES = {
    'pdf': b'%PDF-',
    'jpg': b'\xff\xd8\xff',
    'jpeg': b'\xff\xd8\xff',
    'png': b'\x89PNG\r\n\x1a\n',
}


def extension_of(name) -> str:
    return os.path.splitext(name or '')[1].lstrip('.').lower()


def content_matches(extension, content) -> bool:
    """True if the bytes really are what the extension says."""
    if extension == 'docx':
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                return {'[Content_Types].xml', 'word/document.xml'} <= set(archive.namelist())
        except (zipfile.BadZipFile, ValueError):
            return False
    signature = _SIGNATURES.get(extension)
    return signature is not None and content.startswith(signature)


def reference_for(conversation_id, message_id) -> str:
    """Value stored in messages.attachment_url. Not a public URL and never sent to clients."""
    return f'private://chat/{conversation_id}/{message_id}.enc'


def _path(conversation_id, message_id) -> str:
    return os.path.join(settings.CHAT_ATTACHMENTS_DIR, str(conversation_id), f'{message_id}.enc')


def save(conversation_id, message_id, content) -> None:
    path = _path(conversation_id, message_id)
    encrypted = DocumentEncryptionService.encrypt_bytes(content)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with open(path, 'xb') as target:
            target.write(encrypted)
    except OSError:
        delete(conversation_id, message_id)  # e.g. disk full: leave no partial file
        raise


def read(message) -> bytes:
    """Decrypted bytes. FileNotFoundError if there is no file, ValueError if it cannot be decrypted."""
    if message.attachment_url != reference_for(message.conversation_id, message.id):
        raise FileNotFoundError(message.id)
    return DocumentEncryptionService.read_and_decrypt_file(_path(message.conversation_id, message.id))


def delete(conversation_id, message_id) -> None:
    try:
        os.remove(_path(conversation_id, message_id))
    except FileNotFoundError:
        pass
