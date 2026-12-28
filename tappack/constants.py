from enum import StrEnum


class FileName(StrEnum):
    """

    Fixed file names used by a TAPP module and its build.

    """

    MANIFEST = "manifest.yml"
    AUTOEXEC = "autoexec.be"
    AUTOEXEC_TEMPLATE = "autoexec.be.template"
