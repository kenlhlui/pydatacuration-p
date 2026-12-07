"""Get the FFmpeg file formats."""

import subprocess

from loguru import logger


class FFmpegFileFormats:
    """Get the FFmpeg file formats."""

    def __init__(self) -> None:
        """Initialize the FFmpegFileFormats class."""

    def get_ffmpeg_formats(self) -> list:
        """Get the FFmpeg file formats.

        Returns:
            list: The FFmpeg file formats.
        """

        def parse_ffmpeg_formats(output) -> list:
            """Parse the FFmpeg formats output.

            Args:
                output (str): The FFmpeg formats output.

            Returns:
                list: The FFmpeg file formats.
            """
            formats = []
            lines = output.splitlines()
            parsing_formats = False

            for line in lines:
                if line.strip().startswith('--'):
                    parsing_formats = True
                    continue

                if parsing_formats and line.strip() == '':
                    break

                if parsing_formats:
                    if line.strip().startswith(('D', 'E', 'DE')):
                        parts = line.strip().split(None, 2)
                        if len(parts) >= 2:  # noqa
                            direction = parts[0]
                            format_name = parts[1]
                            description = parts[2] if len(parts) > 2 else ''  # noqa
                            formats.append(
                                {'direction': direction, 'format_name': format_name, 'description': description}
                            )
            return formats

        try:
            result = subprocess.run(
                ['ffmpeg', '-formats', '-hide_banner'],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                check=False,
            )
            output = result.stdout
            formats = parse_ffmpeg_formats(output)

            # A format can be listed under several names, e.g. 'mov,mp4,m4a,3gp,3g2,mj2'.
            format_extensions = [name for f in formats for name in f['format_name'].split(',')]
            # Add '.' prefix to the format extensions
            return ['.' + ext for ext in format_extensions]

        except FileNotFoundError:
            logger.error('FFmpeg is not installed or not found in the system PATH.')
            logger.warning(
                'Please install FFmpeg to get the supported file formats. The media file checks will be skipped.'
            )
            return []

        except Exception as e:
            logger.error(f'An error occurred: {e}')
            return []
