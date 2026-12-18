class NotFoundError(Exception):
    """Raised by a service function when a requested entity does not exist."""


class DuplicateSlugError(Exception):
    """Raised when a post slug collides with an existing one."""


class DuplicatePhotoError(Exception):
    """Raised when an import matches the checksum of an already-imported photo."""


class DuplicateTagNameError(Exception):
    """Raised when renaming a tag to a name another tag already has."""


class EmbeddedPhotoCritiqueError(Exception):
    """Raised when a post section's content contains a '### CODE' heading for
    one of the post's own attached photos — that photo's write-up belongs on
    the photo (critique_photo), not embedded in a post section."""
