"""Test the file extensions taken from ffmpeg's list of demuxers."""

import shutil

import pytest

from pydatacuration.utils.ffmepg_file_formats import FFmpegFileFormats
from pydatacuration.utils.ffmepg_file_formats import parse_ffmpeg_formats


# Trimmed output of `ffmpeg -demuxers -hide_banner` from FFmpeg 6.1.
FFMPEG_6_DEMUXERS = """\
File formats:
 D. = Demuxing supported
 .E = Muxing supported
 --
 D  aac             raw ADTS AAC (Advanced Audio Coding)
 D  alsa            ALSA audio input
 D  matroska,webm   Matroska / WebM
 D  mov,mp4,m4a,3gp,3g2,mj2 QuickTime / MOV
"""

# The same rows as FFmpeg 7 and later print them, with a third flag column marking devices.
FFMPEG_7_DEMUXERS = """\
Formats:
 D.. = Demuxing supported
 .E. = Muxing supported
 ..d = Is a device
 ---
 D   aac             raw ADTS AAC (Advanced Audio Coding)
 D d alsa            ALSA audio input
 D   matroska,webm   Matroska / WebM
 D   mov,mp4,m4a,3gp,3g2,mj2 QuickTime / MOV
"""


def test_should_split_demuxers_listed_under_several_names() -> None:
    assert '.m4a' in parse_ffmpeg_formats(FFMPEG_6_DEMUXERS)


def test_should_read_demuxers_from_ffmpeg_7_layout() -> None:
    assert '.webm' in parse_ffmpeg_formats(FFMPEG_7_DEMUXERS)


def test_should_skip_devices_flagged_since_ffmpeg_7() -> None:
    assert {'.alsa', '.d'}.isdisjoint(parse_ffmpeg_formats(FFMPEG_7_DEMUXERS))


@pytest.mark.skipif(shutil.which('ffmpeg') is None, reason='ffmpeg is not installed')
def test_should_not_return_output_only_formats() -> None:
    # The stream_segment muxer, listed as 'stream_segment,ssegment', is built into every FFmpeg and has no demuxer.
    assert '.ssegment' not in FFmpegFileFormats().get_ffmpeg_formats()


def test_should_add_extensions_of_found_demuxers() -> None:
    assert '.mkv' in parse_ffmpeg_formats(FFMPEG_6_DEMUXERS)


def test_should_not_add_extensions_of_missing_demuxers() -> None:
    assert '.mpg' not in parse_ffmpeg_formats(FFMPEG_6_DEMUXERS)
