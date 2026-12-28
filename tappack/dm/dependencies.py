from __future__ import annotations

import io
import zipfile
from typing import Annotated, Literal

from pydantic import Field, field_validator

from corio import Path, dm, https, iterator
from tappack.obs import logger


class DependencyChannelOverride(dm.Base):
    """

    Dependency source scoped to one channel ID.

    """

    channel: str = Field(min_length=1)
    dependency: Dependency


class DependencyBase(dm.Base):
    """

    Shared channel-override handling for every dependency source.

    """

    channels: iterator.ilist[DependencyChannelOverride] = Field(
        default_factory=iterator.ilist,
        alias=".channels",
    )

    @field_validator("channels")
    @classmethod
    def require_unique_channels(
        cls,
        channels: iterator.ilist[DependencyChannelOverride],
    ) -> iterator.ilist[DependencyChannelOverride]:
        """

        Reject overrides that repeat a channel ID.

        """
        channel_ids = [override.channel for override in channels]
        if len(channel_ids) != len(set(channel_ids)):
            raise ValueError("Channel overrides must have unique channel IDs.")
        return channels

    def for_channel(self, channel_id: str | None) -> DependencySource | None:
        """

        Resolve the source for a channel, falling back to this source.

        """
        override = self.channels.channel.get(channel_id)
        if override:
            return override.dependency.for_channel(channel_id)
        return self


class ArchiveDependency(DependencyBase):
    """

    Dependency delivered as a zip archive over a download URL.

    """

    def get_url(self) -> str:
        """

        Download location for the archive; supplied by each subclass.

        """
        raise NotImplementedError

    def get_content(self, name: str) -> bytes:
        """

        Download the archive bytes for the named dependency.

        """
        url = self.get_url()
        logger.info(f'Downloading dependency "{name}" from "{url}".')
        response = https.client.get(url)
        response.raise_for_status()
        return response.content

    def iter_files(self, name: str, prefix: Path, _channel_id: str | None) -> dict[Path, bytes]:
        """

        Read the archive members keyed by their prefixed archive paths.

        """
        with zipfile.ZipFile(io.BytesIO(self.get_content(name))) as archive:
            return {
                prefix / info.filename: archive.read(info.filename)
                for info in archive.filelist
                if not info.is_dir()
            }


class URL(ArchiveDependency):
    """

    Dependency archive fetched directly from a URL.

    """

    type: Literal["URL"] = Field(alias=".type")
    url: str

    def get_url(self) -> str:
        return self.url


class LocalPath(DependencyBase):
    """

    Dependency built from a local module directory.

    """

    type: Literal["LocalPath"] = Field(alias=".type")
    path: Path

    @field_validator("path")
    @classmethod
    def require_existing_directory(cls, path: Path) -> Path:
        """

        Reject a local dependency path that is not a directory.

        """
        if not path.is_dir():
            raise ValueError(f'Local dependency path "{path}" is not a directory.')
        return path.resolve()

    def iter_files(self, name: str, prefix: Path, channel_id: str | None) -> dict[Path, bytes]:
        """

        Build the local module and collect its files under the prefix.

        """
        from tappack.package import Package

        package = Package(self.path, name=name, channel_id=channel_id)
        return package.iter_files(prefix)


class GitHubReleaseAsset(ArchiveDependency):
    """

    Dependency archive taken from a GitHub release asset.

    """

    type: Literal["GitHubReleaseAsset"] = Field(alias=".type")
    org: str
    repo: str
    filename: str
    version: str | None = None
    prefix: str = "v"

    def get_url(self) -> str:
        """

        Build the asset URL, resolving the latest release tag when needed.

        """
        if self.version:
            tag = f"{self.prefix}{self.version}"
        else:
            url = f"https://api.github.com/repos/{self.org}/{self.repo}/releases/latest"
            response = https.client.get(
                url,
                headers={
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                },
            )
            response.raise_for_status()
            tag = response.json().get("tag_name")
            if not tag:
                raise ValueError(f'No release tag found for "{self.org}/{self.repo}".')

        return (
            f"https://github.com/{self.org}/{self.repo}/releases/download/"
            f"{tag}/{self.filename}"
        )


DependencySource = Annotated[
    URL | LocalPath | GitHubReleaseAsset,
    Field(discriminator="type"),
]


class ChannelDependency(DependencyBase):
    """

    Dependency that only exists as a set of channel overrides.

    """

    channels: iterator.ilist[DependencyChannelOverride] = Field(alias=".channels")

    def for_channel(self, channel_id: str | None) -> DependencySource | None:
        """

        Resolve the override for a channel, or nothing when unmatched.

        """
        override = self.channels.channel.get(channel_id)
        if override is None:
            return None
        return override.dependency.for_channel(channel_id)


class Dependency(dm.Root):
    """

    Root wrapper around a plain or channel-only dependency source.

    """

    root: DependencySource | ChannelDependency

    def for_channel(self, channel_id: str | None) -> DependencySource | None:
        """

        Resolve the source to use for a channel.

        """
        return self.root.for_channel(channel_id)


class DependencyEntry(dm.Base):
    """

    Named dependency declaration from the manifest.

    """

    name: str = Field(min_length=1)
    source: DependencySource | ChannelDependency

    def for_channel(self, channel_id: str | None) -> DependencySource | None:
        """

        Resolve the source to use for a channel.

        """
        return self.source.for_channel(channel_id)
