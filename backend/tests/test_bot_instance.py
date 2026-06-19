"""Slice 6: the previously-separate Bot instances are now one shared singleton.

(main and db_com are already imported by conftest. tasks is intentionally NOT imported here:
it builds its own Dispatcher and would re-attach the shared stars_router to a second
dispatcher — that dual-dispatcher concern is R4, resolved in a later slice. tasks.bot is
get_bot() by construction, so it is the same object whenever tasks is imported.)
"""

import db_com
import main
from app.bot.instance import get_bot


def test_main_and_db_com_share_one_bot():
    assert main.bot is db_com.bot
    assert main.bot is get_bot()
