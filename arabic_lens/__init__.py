"""Arabic Lens — external screen translation for Windows."""
from .version import APP_VERSION as __version__

import os

# numpy's matrix library reserves some 30 MB for each processor core as soon as
# it is imported. Nothing here multiplies matrices large enough to need that.
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
