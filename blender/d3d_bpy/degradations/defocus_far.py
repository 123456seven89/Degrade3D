"""Far-focus defocus: same lens model as ``defocus``, focused on the back of
the scene instead (95th depth percentile of the central 60 % crop, clamped
to [5.5, 11] m in the paper), so the foreground blurs."""
from __future__ import annotations

from . import defocus

NAME = "defocus_far"
DEFAULTS = dict(defocus.DEFAULTS, focus_percentile=95, central_frac=0.60,
                min_focus_m=5.5, max_focus_m=11.0, fallback_focus_m=6.0)
LEVEL_KEYS = defocus.LEVEL_KEYS

prepare = defocus.prepare
begin_level = defocus.begin_level
render_frame = defocus.render_frame
finish = defocus.finish
