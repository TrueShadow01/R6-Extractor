"""Qt subprocess handling shared by the desktop and audit tools"""

import codecs

from PySide6.QtCore import QProcess, Signal

from app_runtime import worker_arguments, worker_executable

class WorkerProcess(QProcess):
    text_ready = Signal(str)
    start_failed = Signal(str)

    def __init__(self, parent, directory=None):
        super().__init__(parent)
        if directory is not None:
            self.setWorkingDirectory(str(directory))

        self.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.readyReadStandardOutput.connect(self._read_output)
        self.errorOccurred.connect(self._process_error)

        # flush before a completion handler can start the next export part
        self.finished.connect(self._finish_output)

    def start_worker(self, worker, arguments):
        self.start(worker_executable(), worker_arguments(worker, arguments))

    def _read_output(self, *, final=False):
        data = bytes(self.readAllStandardOutput())
        text = self._decoder.decode(data, final=final)
        if text:
            self.text_ready.emit(text)

    def _finish_output(self):
        self._read_output(final=True)
        self._decoder.reset()

    def _process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.start_failed.emit(self.errorString())
