import errno

from PIL import UnidentifiedImageError

_ERRNO_HINTS = {
    errno.ENOENT: "File not found inside the container. Check the library's volume mount.",
    errno.EACCES: "Permission denied reading the file. Check the mount's read access.",
    errno.EPERM: "Permission denied reading the file. Check the mount's read access.",
    errno.ENOSPC: "The derivatives volume is full.",
}


def describe_error(exc: BaseException) -> str:
    """A plain-language hint for an error that left an item unprocessed, for
    showing on the item itself. The raw exception still goes to the job log
    and stdout -- this is what a person reads first."""
    if isinstance(exc, UnidentifiedImageError):
        return "Unsupported or corrupt image file."
    if isinstance(exc, OSError) and exc.errno in _ERRNO_HINTS:
        return _ERRNO_HINTS[exc.errno]
    return str(exc) or type(exc).__name__
