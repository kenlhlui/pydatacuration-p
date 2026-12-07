"""Test the file extensions taken from ffmpeg's format list."""

import shutil

import pytest

from pydatacuration.utils.ffmepg_file_formats import FFmpegFileFormats


@pytest.mark.skipif(shutil.which('ffmpeg') is None, reason='ffmpeg is not installed')
def test_should_split_formats_listed_under_several_names() -> None:
    # ffmpeg lists the QuickTime demuxer as 'mov,mp4,m4a,3gp,3g2,mj2'.
    assert '.m4a' in FFmpegFileFormats().get_ffmpeg_formats()
