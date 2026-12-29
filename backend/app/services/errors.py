class PipelineError(Exception):
    """Base class for errors that should be shown to the user."""


class CancellationRequested(PipelineError):
    pass


class YouTubeError(PipelineError):
    pass


class AcquisitionError(PipelineError):
    pass


class AudioError(PipelineError):
    pass


class SeparationError(PipelineError):
    pass
