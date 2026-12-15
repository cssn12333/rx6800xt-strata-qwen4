"""Local Strata entry point. One recovery attempt for a stopped CPU picture reader."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / 'control'))
from serve import server

class LocalVision(server.Vision):
    def encode(self, source, keep=()):
        # The caller holds the request FIFO. The reader lock is reentrant.
        with self.lock:
            try:
                return super().encode(source, keep)
            except (ValueError, BrokenPipeError) as err:
                stopped = str(err) == 'the image could not be read: the vision encoder stopped'
                if not self.cpu_only or not (stopped or isinstance(err, BrokenPipeError)):
                    raise
                if isinstance(source, str) and not source.startswith('data:'):
                    raise
                code = self.proc.poll() if self.proc is not None else None
                print(f'[local] CPU picture reader stopped (status {code}). Retrying the image once.', flush=True)
                self.unload()
                self.restart()
                return super().encode(source, keep)

server.Vision = LocalVision
if __name__ == '__main__':
    sys.exit(server.main())
