import random

import pytest
from pydantic import ValidationError

from tappack.dm.dependencies import Dependency

FUZZ_SEED = 0x7AFC


def url_source(url: str, channels: list[dict] | None = None) -> dict:
    source = {'.type': 'URL', 'url': url}
    if channels is not None:
        source['.channels'] = channels
    return source


def test_for_channel_fuzz_resolves_each_override() -> None:
    rng = random.Random(FUZZ_SEED)
    for _ in range(50):
        count = rng.randint(1, 5)
        channels = [f'chan-{rng.randint(0, 99999)}' for _ in range(count)]
        channels = list(dict.fromkeys(channels))
        overrides = [
            {'channel': channel, 'dependency': url_source(f'https://pkgs.invalid/{i}.tapp')}
            for i, channel in enumerate(channels)
        ]
        dependency = Dependency.model_validate(url_source('https://pkgs.invalid/base.tapp', overrides))

        for i, channel in enumerate(channels):
            assert dependency.for_channel(channel).url == f'https://pkgs.invalid/{i}.tapp'

        unknown = f'chan-missing-{rng.randint(0, 99999)}'
        assert dependency.for_channel(unknown).url == 'https://pkgs.invalid/base.tapp'
        assert dependency.for_channel(None).url == 'https://pkgs.invalid/base.tapp'


def test_for_channel_follows_chained_overrides() -> None:
    nested = url_source(
        'https://pkgs.invalid/base.tapp',
        [
            {
                'channel': 'beta',
                'dependency': url_source(
                    'https://pkgs.invalid/beta.tapp',
                    [{'channel': 'beta', 'dependency': url_source('https://pkgs.invalid/beta2.tapp')}],
                ),
            },
        ],
    )
    dependency = Dependency.model_validate(nested)
    assert dependency.for_channel('beta').url == 'https://pkgs.invalid/beta2.tapp'
    assert dependency.for_channel('other').url == 'https://pkgs.invalid/base.tapp'


def test_channel_only_dependency_requires_a_match() -> None:
    dependency = Dependency.model_validate(
        {
            '.channels': [
                {'channel': 'stable', 'dependency': url_source('https://pkgs.invalid/stable.tapp')},
            ],
        }
    )
    assert dependency.for_channel('stable').url == 'https://pkgs.invalid/stable.tapp'
    assert dependency.for_channel('preview') is None
    assert dependency.for_channel(None) is None


def test_channel_only_dependency_rejects_duplicate_channels() -> None:
    with pytest.raises(ValidationError):
        Dependency.model_validate(
            {
                '.channels': [
                    {'channel': 'dup', 'dependency': url_source('https://pkgs.invalid/a.tapp')},
                    {'channel': 'dup', 'dependency': url_source('https://pkgs.invalid/b.tapp')},
                ],
            }
        )
