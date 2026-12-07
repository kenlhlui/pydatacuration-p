"""Get the FFmpeg file formats."""

import subprocess

from loguru import logger


# ffmpeg names demuxers after formats, not file extensions. These extensions have no demuxer of their own name, so
# they are added for the demuxer that reads them.
EXTENSION_ALIASES = {
    'aac': ['adts'],
    'aiff': ['aif'],
    'asf': ['wma', 'wmv'],
    'matroska': ['mkv'],
    'mov': ['avif', 'f4v', 'ismv'],
    'mp3': ['mp2'],
    'mpeg': ['mpg', 'vob'],
    'mpegts': ['m2ts', 'mts', 'ts'],
    'ogg': ['oga', 'ogv', 'opus', 'spx'],
    'webp_pipe': ['webp'],
}


def parse_ffmpeg_formats(output: str) -> list:
    """Get the file extensions from the output of `ffmpeg -demuxers`.

    Args:
        output (str): The output, e.g. a row ' D  matroska,webm   Matroska / WebM' per demuxer.

    Returns:
        list: The file extensions, with a '.' prefix.
    """
    names = []
    for row in output.partition('--\n')[2].splitlines():
        columns = row.split()
        # FFmpeg 7 added a 'd' column for devices, such as ' D d alsa', which are not file types.
        if len(columns) < 2 or columns[1] == 'd':  # noqa: PLR2004
            continue
        # A demuxer can be listed under several names, e.g. 'mov,mp4,m4a,3gp,3g2,mj2'.
        names.extend(columns[1].split(','))
    aliases = [alias for name in names for alias in EXTENSION_ALIASES.get(name, [])]
    return ['.' + name for name in names + aliases]


class FFmpegFileFormats:
    """Get the FFmpeg file formats."""

    def __init__(self) -> None:
        """Initialize the FFmpegFileFormats class."""

    def get_ffmpeg_formats(self) -> list:
        """Get the FFmpeg file formats.

        Returns:
            list: The FFmpeg file formats.
        """
        try:
            result = subprocess.run(
                ['ffmpeg', '-demuxers', '-hide_banner'],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                check=False,
            )
            return parse_ffmpeg_formats(result.stdout)

        except FileNotFoundError:
            logger.error('FFmpeg is not installed or not found in the system PATH.')
            logger.warning(
                'Please install FFmpeg to get the supported file formats. The media file checks will be skipped.'
            )
            return []

        except Exception as e:
            logger.error(f'An error occurred: {e}')
            return []
