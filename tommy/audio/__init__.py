"""Audio types shared by every pipeline stage."""

import numpy as np
import numpy.typing as npt

# One chunk of mono 16-bit PCM audio at Settings.sample_rate.
AudioFrame = npt.NDArray[np.int16]
