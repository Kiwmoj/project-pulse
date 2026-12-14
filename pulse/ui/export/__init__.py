"""Writing what is on screen out to a file the student keeps.

Nothing here reaches the network. A file is written where the student chose
to put it, with the figures the page is showing and nothing added.
"""

from pulse.ui.export.report_pdf import report_html, write_report_pdf
from pulse.ui.export.text_files import write_text

__all__ = ["report_html", "write_report_pdf", "write_text"]
