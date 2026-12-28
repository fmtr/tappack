from __future__ import annotations

from typing import Any

from pydantic import Field, field_validator

from corio import Constants, Path, dm, iterator, version
from tappack.constants import FileName
from tappack.dm.dependencies import DependencyEntry


class Metadata(dm.Base):
    """

    Project metadata from the manifest `metadata` section.

    """

    version: str | None = None
    org_github: str = Constants.ORG_NAME
    org_friendly: str = Constants.ORG_NAME_FRIENDLY
    description: str | None = None
    docs: dict[str, Any] = Field(default_factory=dict)
    link_id: str | None = None

    @property
    def version_obj(self) -> version.Version:
        """

        Parse the declared version, rejecting a missing one.

        """
        if self.version is None:
            raise ValueError("Project metadata must define a version.")

        return version.Version.parse(self.version)


class AutoexecSettings(dm.Base):
    """

    Autoexec generation settings that a channel override may change.

    """

    import_enabled: bool = Field(default=False, alias="import")


class Autoexec(AutoexecSettings):
    """

    Autoexec settings plus per-channel overrides.

    """

    channels: iterator.ilist[AutoexecChannelOverride] = Field(
        default_factory=iterator.ilist,
        alias=".channels",
    )

    @field_validator("channels")
    @classmethod
    def require_unique_channels(
        cls,
        channels: iterator.ilist[AutoexecChannelOverride],
    ) -> iterator.ilist[AutoexecChannelOverride]:
        """

        Reject overrides that repeat a channel ID.

        """
        channel_ids = [override.channel for override in channels]
        if len(channel_ids) != len(set(channel_ids)):
            raise ValueError("Channel overrides must have unique channel IDs.")
        return channels

    def for_channel(self, channel_id: str | None) -> AutoexecSettings:
        """

        Return the override for a channel, else the base settings.

        """
        override = self.channels.channel.get(channel_id)
        if override:
            return override
        return self


class AutoexecChannelOverride(AutoexecSettings):
    """

    Autoexec settings scoped to one channel ID.

    """

    channel: str = Field(min_length=1)


class Manifest(dm.Base):
    """

    Parsed `manifest.yml` for a TAPP module.

    """

    name: str | None = None
    metadata: Metadata = Field(default_factory=Metadata)
    autoexec: Autoexec = Field(default_factory=Autoexec)
    dependencies: list[DependencyEntry] = Field(default_factory=list)

    @field_validator("dependencies")
    @classmethod
    def require_unique_dependency_names(
        cls,
        dependencies: list[DependencyEntry],
    ) -> list[DependencyEntry]:
        """

        Reject a manifest that declares the same dependency name twice.

        """
        names = set()
        for dependency in dependencies:
            if dependency.name in names:
                raise ValueError(f'Duplicate dependency name "{dependency.name}".')
            names.add(dependency.name)
        return dependencies

    @classmethod
    def in_directory(cls, directory: Path) -> Manifest:
        """

        Load the nearest manifest above the directory, or an empty one.

        """
        directory_path = Path(directory).resolve()
        try:
            manifest_path = directory_path.find_up(FileName.MANIFEST)
        except FileNotFoundError:
            return cls()

        return cls.model_validate(manifest_path.read_yaml() or {})
