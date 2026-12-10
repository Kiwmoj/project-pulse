"""Custom dialogs.

Qt's stock dialogs do not match the rest of the application, so Pulse builds
its own on a shared frame: the same header, the same footer, the same
validation behaviour everywhere.
"""

from pulse.ui.dialogs.activity_dialog import ActivityDialog
from pulse.ui.dialogs.base import PulseDialog
from pulse.ui.dialogs.confirm import confirm
from pulse.ui.dialogs.exercise_dialog import ExerciseDialog
from pulse.ui.dialogs.fields import FormField
from pulse.ui.dialogs.plan_dialog import PlanDialog
from pulse.ui.dialogs.schedule_dialog import ScheduleDialog

__all__ = [
    "ActivityDialog",
    "ExerciseDialog",
    "FormField",
    "PlanDialog",
    "PulseDialog",
    "ScheduleDialog",
    "confirm",
]
